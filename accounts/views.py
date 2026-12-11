"""
The authentication API: sign up, verify email, log in (with optional 2FA),
log out, magic links, forgot/reset password, and the current user.

Account settings (password, email, sessions, 2FA setup, delete) are in
account_views.py; Google/GitHub sign-in is in oauth.py.
"""

import time

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import services
from .models import OneTimeCode, RecoveryCode
from .serializers import LoginSerializer, MeSerializer, SignupSerializer, UserSerializer
from .services import REMEMBER_ME_SECONDS  # noqa: F401  (re-exported for tests)

User = get_user_model()

RESEND_COOLDOWN_SECONDS = 60


class CsrfProtectedMixin:
    """
    Require a valid CSRF token, even for visitors who aren't logged in.

    DRF only checks CSRF for requests from logged-in users. Sign-up and login
    are made by logged-out visitors, but they still change state (they create
    an account and start a session), so another site must not be able to
    submit them from a victim's browser. This runs the same check Django uses
    for its own forms and answers with a JSON 403 when it fails.
    """

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            SessionAuthentication().enforce_csrf(request)


class PublicView(CsrfProtectedMixin, APIView):
    """Base for endpoints logged-out visitors can call."""

    permission_classes = [AllowAny]


def detail(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"detail": message}, status=code)


@api_view(["GET"])
@permission_classes([AllowAny])  # opts out of the default IsAuthenticated
def health(request):
    """GET /api/health/ — a quick check that the API is up."""
    return Response({"status": "ok"})


# --- Sign up and email verification ---------------------------------------------

class SignupView(PublicView):
    """
    POST /api/auth/signup/  {"name", "email", "password"}

    201: the account was created, a 6-digit code was emailed, and the visitor
         is logged in (the app stays locked until the email is verified).
    400: validation errors, keyed by field, e.g. {"email": ["..."]}.
    403: missing or wrong CSRF token.
    """

    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)  # sends the 400 for us

        try:
            # Two sign-ups with the same email at the same moment can both pass
            # the "already exists" check; the database's unique constraint is
            # the real guarantee, so turn its error into a normal 400.
            with transaction.atomic():
                user = serializer.save()
        except IntegrityError:
            raise ValidationError({"email": ["An account with this email already exists."]})

        services.send_verification_code(user)

        # Start a session: Django stores it in the django_session table and
        # sends its id to the browser in the httpOnly `sessionid` cookie.
        login(request, user)

        return Response({"user": UserSerializer(user).data}, status=status.HTTP_201_CREATED)


class VerifyEmailView(CsrfProtectedMixin, APIView):
    """
    POST /api/auth/verify-email/  {"code": "123456"}   (logged in)

    200: verified.  400: wrong or expired code.
    Each code allows 5 wrong guesses; a 6-digit code has a million values,
    so guessing is hopeless within that limit.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "code"

    def post(self, request):
        user = request.user
        if user.email_verified:
            return Response({"user": UserSerializer(user).data})

        code = str(request.data.get("code", "")).strip()
        record = user.one_time_codes.filter(purpose=OneTimeCode.Purpose.VERIFY_EMAIL, used_at__isnull=True).first()
        if record is None or not record.is_usable:
            return detail("This code has expired. Send a new one.")
        if not record.verify(code):
            left = OneTimeCode.MAX_ATTEMPTS - record.attempts
            if left <= 0:
                return detail("Too many wrong attempts. Send a new code.")
            return detail(f"That code isn't right. {left} attempt{'s' if left != 1 else ''} left.")

        user.email_verified = True
        user.save(update_fields=["email_verified"])
        return Response({"user": UserSerializer(user).data})


class ResendVerificationView(CsrfProtectedMixin, APIView):
    """POST /api/auth/verify-email/resend/   (logged in) — emails a new code."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email"

    def post(self, request):
        user = request.user
        if user.email_verified:
            return detail("Your email is already verified.")
        last = user.one_time_codes.filter(purpose=OneTimeCode.Purpose.VERIFY_EMAIL).first()
        if last:
            wait = RESEND_COOLDOWN_SECONDS - int((timezone.now() - last.created_at).total_seconds())
            if wait > 0:
                return Response(
                    {"detail": f"Wait {wait} seconds before sending another code.", "retry_after": wait},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
        services.send_verification_code(user)
        return Response({"detail": "We sent a new code.", "retry_after": RESEND_COOLDOWN_SECONDS})


# --- Log in and out ------------------------------------------------------------

class LoginView(PublicView):
    """
    POST /api/auth/login/  {"email", "password", "remember"}

    200: {"user": ...} logged in, or {"mfa_required": true} when the account
         uses two-factor authentication (then POST the code to /login/2fa/).
    400: wrong email or password (one message for both, see below).
    403: missing or wrong CSRF token.
    429: too many attempts from this IP address; try again later.
    """

    # Slows down password guessing: limited attempts per minute per IP
    # address. The rate is THROTTLE_RATES["login"] in settings.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # authenticate() finds the user by USERNAME_FIELD (email) and checks
        # the password against the stored hash. It returns None for a wrong
        # password, an unknown email, or a deactivated account. When the email
        # is unknown it still runs the password hasher once, so the response
        # takes about as long either way and timing can't reveal which emails
        # have accounts.
        user = authenticate(request, email=data["email"], password=data["password"])
        if user is None:
            # Deliberately the same message for "no such email" and "wrong
            # password", so this endpoint can't be used to find out who has an
            # account.
            return detail("Incorrect email or password.")

        # login() (inside finish_login) stores the user's id in the session
        # and gives the session a new id ("rotating" it), so a session id an
        # attacker planted before login is useless afterwards. With
        # remember=False the cookie is deleted when the browser closes.
        if services.finish_login(request, user, data["remember"]) == "mfa_required":
            return Response({"mfa_required": True})
        return Response({"user": UserSerializer(user).data})


class LoginMfaView(PublicView):
    """
    POST /api/auth/login/2fa/  {"code"}  — second step of logging in.

    Accepts a 6-digit code from the authenticator app, or a recovery code.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        pending = request.session.get("mfa_pending")
        if not pending or time.time() - pending["started"] > services.MFA_PENDING_SECONDS:
            request.session.pop("mfa_pending", None)
            return detail("Your login timed out. Enter your password again.", status.HTTP_401_UNAUTHORIZED)

        user = User.objects.filter(pk=pending["user_id"], is_active=True).first()
        code = str(request.data.get("code", "")).strip()
        if user is None or not code:
            return detail("Enter the code from your authenticator app.")
        if not (services.verify_totp(user, code) or RecoveryCode.use(user, code)):
            return detail("That code didn't work. Try the newest one in your app.")

        del request.session["mfa_pending"]
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session.set_expiry(services.REMEMBER_ME_SECONDS if pending["remember"] else 0)
        return Response({"user": UserSerializer(user).data})


class LogoutView(PublicView):
    """
    POST /api/auth/logout/

    204: logged out (also when you weren't logged in).

    A POST, not a GET: with GET, any page or <img> tag could log you out.
    """

    def post(self, request):
        # logout() deletes the session row from the database and clears the
        # cookie's data, so the old session id stops working everywhere.
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Magic link ----------------------------------------------------------------

class EmailOnlySerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return value.strip().lower()


class MagicLinkRequestView(PublicView):
    """
    POST /api/auth/magic-link/  {"email"}

    Always 200 with the same message, whether or not the account exists, so
    this can't be used to check who has an account. The link is emailed only
    when it does.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email"

    def post(self, request):
        serializer = EmailOnlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data["email"], is_active=True).first()
        if user:
            services.send_magic_link(user)
        return Response({"detail": "If an account exists for that email, we sent a login link."})


class MagicLinkLoginView(PublicView):
    """
    POST /api/auth/magic-link/login/  {"token"}

    The emailed link opens a page that POSTs the token here. Following a link
    is a GET, and GETs shouldn't change anything (mail scanners open links to
    check them), so the page does the POST.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "code"

    def post(self, request):
        token = str(request.data.get("token", ""))
        record = OneTimeCode.find_link_token(OneTimeCode.Purpose.MAGIC_LINK, token) if token else None
        if record is None or not record.is_usable or not record.user.is_active:
            return detail("This login link has expired or was already used. Ask for a new one.")
        record.used_at = timezone.now()
        record.save(update_fields=["used_at"])

        user = record.user
        if not user.email_verified:  # they just proved they read this inbox
            user.email_verified = True
            user.save(update_fields=["email_verified"])

        if services.finish_login(request, user, remember=True) == "mfa_required":
            return Response({"mfa_required": True})
        return Response({"user": UserSerializer(user).data})


# --- Forgot and reset password ---------------------------------------------------

class ForgotPasswordView(PublicView):
    """POST /api/auth/password/forgot/  {"email"} — always the same 200 answer."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email"

    def post(self, request):
        serializer = EmailOnlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email__iexact=serializer.validated_data["email"], is_active=True).first()
        if user:
            services.send_password_reset(user)
        return Response({"detail": "If an account exists for that email, we sent a reset link."})


def user_from_reset_link(uid, token):
    """The user a reset link is for, or None if the link is invalid or expired."""
    try:
        pk = force_str(urlsafe_base64_decode(uid))
        user = User.objects.get(pk=pk, is_active=True)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return None
    return user if default_token_generator.check_token(user, token) else None


class ResetPasswordCheckView(PublicView):
    """POST /api/auth/password/reset/check/  {"uid", "token"} — is this link still good?"""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "code"

    def post(self, request):
        user = user_from_reset_link(request.data.get("uid", ""), request.data.get("token", ""))
        if user is None:
            return detail("This reset link has expired or was already used.")
        return Response({"email": user.email})


class ResetPasswordView(PublicView):
    """
    POST /api/auth/password/reset/  {"uid", "token", "password"}

    Sets the new password and logs the account out everywhere: someone
    resetting their password may be locking out an intruder.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "code"

    def post(self, request):
        user = user_from_reset_link(request.data.get("uid", ""), request.data.get("token", ""))
        if user is None:
            return detail("This reset link has expired or was already used.")

        password = request.data.get("password", "")
        try:
            validate_password(password, user=user)
        except DjangoValidationError as exc:
            raise ValidationError({"password": list(exc.messages)})

        user.set_password(password)
        user.email_verified = True  # the link reached their inbox
        user.save()
        end_sessions(user)
        return Response({"detail": "Your password has been changed."})


def end_sessions(user, keep_session_key=None):
    """Log `user` out of every session except `keep_session_key`."""
    others = user.sessions.exclude(session_key=keep_session_key)
    Session.objects.filter(session_key__in=others.values_list("session_key", flat=True)).delete()
    others.delete()


# --- The current user ------------------------------------------------------------

class MeView(CsrfProtectedMixin, APIView):
    """
    GET   /api/auth/me/          who is logged in (403 when nobody is)
    PATCH /api/auth/me/ {name}   change the display name
    """

    def get(self, request):
        return Response({"user": MeSerializer(request.user).data})

    def patch(self, request):
        serializer = MeSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"user": serializer.data})
