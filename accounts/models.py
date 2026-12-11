import secrets

from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac


class UserManager(BaseUserManager):
    """Creates users keyed by email instead of username."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        # set_password hashes the password (Argon2, see settings); the plain
        # text is never stored. A None password marks the account as having no
        # usable password, e.g. for people who only sign in with GitHub.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("email_verified", True)  # created from the terminal, so trusted
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("A superuser must have is_staff=True and is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """
    A T-Table account. Signs in with email; there is no username.

    Inherited from AbstractUser: password, last_login, is_active, is_staff,
    is_superuser, date_joined, groups and user_permissions.
    """

    # Remove fields we don't use. The sign-up form asks for one full name.
    username = None
    first_name = None
    last_name = None

    email = models.EmailField("email address", unique=True)
    name = models.CharField(max_length=150)
    # Set once the person proves they can read mail sent to `email`
    # (a sign-up code, a reset or magic link, or a provider like Google).
    email_verified = models.BooleanField(default=False)

    # Two-factor authentication with an authenticator app (TOTP).
    # The secret is what the app and the server both use to derive codes.
    totp_secret = models.CharField(max_length=64, blank=True)
    totp_enabled = models.BooleanField(default=False)
    # The last 30-second time step a code was accepted for, so the same code
    # can't be used twice (a "replay").
    totp_last_step = models.BigIntegerField(null=True, blank=True)

    USERNAME_FIELD = "email"  # what people log in with
    REQUIRED_FIELDS = ["name"]  # asked for by `createsuperuser`, besides email and password

    objects = UserManager()

    class Meta:
        ordering = ["-date_joined"]

    def __str__(self):
        return self.email

    # Django's admin and other code call these to show a person's name.
    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name.split(" ")[0] if self.name else self.email

    @property
    def initials(self):
        parts = self.name.split()
        if not parts:
            return self.email[:1].upper()
        return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper()


def keyed_hash(value, purpose):
    """
    A hash of `value` that also depends on SECRET_KEY (an HMAC).

    Used for short codes and tokens we store. A 6-digit code has only a million
    possibilities, so a plain hash could be reversed by trying them all; with
    the secret key mixed in, a leaked database alone isn't enough.
    """
    return salted_hmac(f"ttable.{purpose}", value, algorithm="sha256").hexdigest()


class OneTimeCode(models.Model):
    """
    A short-lived secret sent by email: a 6-digit code (verify an email
    address) or a long random token in a link (magic-link login).

    Only a keyed hash is stored, never the code itself, and each one works once.
    """

    class Purpose(models.TextChoices):
        VERIFY_EMAIL = "verify_email", "Verify email"
        CHANGE_EMAIL = "change_email", "Change email"
        MAGIC_LINK = "magic_link", "Magic link"

    MAX_ATTEMPTS = 5  # wrong guesses allowed before the code is dead

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="one_time_codes")
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    code_hash = models.CharField(max_length=64)
    # Where it was sent. For CHANGE_EMAIL this is the new address.
    email = models.EmailField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "purpose", "-created_at"])]

    @classmethod
    def issue(cls, user, purpose, email, lifetime, *, link=False):
        """
        Create a code, cancel older unused ones for the same purpose, and return
        (record, plain_code). The plain code is only ever in memory and the email.
        """
        cls.objects.filter(user=user, purpose=purpose, used_at__isnull=True).update(used_at=timezone.now())
        plain = secrets.token_urlsafe(32) if link else f"{secrets.randbelow(10**6):06d}"
        record = cls.objects.create(
            user=user,
            purpose=purpose,
            email=email,
            code_hash=keyed_hash(plain, purpose),
            expires_at=timezone.now() + lifetime,
        )
        return record, plain

    @property
    def is_usable(self):
        return self.used_at is None and self.expires_at > timezone.now() and self.attempts < self.MAX_ATTEMPTS

    # Not named check(): Django models already have a check() for system checks.
    def verify(self, plain):
        """Count the attempt and compare in constant time (no timing leaks)."""
        self.attempts += 1
        ok = constant_time_compare(keyed_hash(plain, self.purpose), self.code_hash)
        if ok:
            self.used_at = timezone.now()
        self.save(update_fields=["attempts", "used_at"])
        return ok

    @classmethod
    def find_link_token(cls, purpose, plain):
        """Look a link token up by its hash (links carry no user id)."""
        return cls.objects.filter(purpose=purpose, code_hash=keyed_hash(plain, purpose)).select_related("user").first()


class RecoveryCode(models.Model):
    """Single-use backup codes for when the authenticator app is lost."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recovery_codes")
    code_hash = models.CharField(max_length=64)
    used_at = models.DateTimeField(null=True, blank=True)

    @staticmethod
    def normalize(code):
        return code.replace("-", "").replace(" ", "").lower()

    @classmethod
    def regenerate(cls, user, count=10):
        cls.objects.filter(user=user).delete()
        codes = [f"{secrets.token_hex(4)[:4]}-{secrets.token_hex(4)[:4]}" for _ in range(count)]
        cls.objects.bulk_create(
            [cls(user=user, code_hash=keyed_hash(cls.normalize(c), "recovery")) for c in codes]
        )
        return codes

    @classmethod
    def use(cls, user, code):
        record = cls.objects.filter(
            user=user, used_at__isnull=True, code_hash=keyed_hash(cls.normalize(code), "recovery")
        ).first()
        if record is None:
            return False
        record.used_at = timezone.now()
        record.save(update_fields=["used_at"])
        return True


class SocialAccount(models.Model):
    """A Google or GitHub account linked to a user, for "Sign in with ..."."""

    class Provider(models.TextChoices):
        GOOGLE = "google", "Google"
        GITHUB = "github", "GitHub"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="social_accounts")
    provider = models.CharField(max_length=20, choices=Provider.choices)
    # The provider's permanent id for the person. Emails can change; this can't.
    uid = models.CharField(max_length=255)
    email = models.EmailField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "uid"], name="unique_provider_uid"),
            models.UniqueConstraint(fields=["user", "provider"], name="one_account_per_provider"),
        ]

    def __str__(self):
        return f"{self.get_provider_display()} ({self.email or self.uid})"


class UserSession(models.Model):
    """
    Which logged-in sessions belong to which user, with the device details the
    Settings page shows. Django's own session table can't be searched by user
    (its data is encoded), so we keep this list alongside it.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sessions")
    session_key = models.CharField(max_length=40, unique=True)
    user_agent = models.CharField(max_length=300, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-last_seen"]

    @property
    def device(self):
        """A rough "Chrome on Windows" label from the User-Agent header."""
        ua = self.user_agent
        browser = next(
            (name for key, name in [("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                                    ("Chrome/", "Chrome"), ("Safari/", "Safari")] if key in ua),
            "Unknown browser",
        )
        system = next(
            (name for key, name in [("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                                    ("Windows", "Windows"), ("Mac OS X", "macOS"), ("Linux", "Linux")] if key in ua),
            "unknown device",
        )
        return f"{browser} on {system}"
