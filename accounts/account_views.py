"""
The Settings page's security API, for a logged-in user: change password and
email, see and end sessions, disconnect Google/GitHub, two-factor
authentication, and deleting the account.
"""

import pyotp
import segno
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import services
from .models import OneTimeCode, RecoveryCode, SocialAccount, User, UserSession
from .serializers import MeSerializer
from .views import CsrfProtectedMixin, EmailOnlySerializer, detail, end_sessions

DELETE_CONFIRMATION = "delete my account"


def check_current_password(user, password):
    """
    Sensitive changes ask for the current password again, so someone using an
    unlocked laptop can't take over the account. People who only sign in with
    Google/GitHub have no password, so there's nothing to ask for.
    """
    if user.has_usable_password() and not user.check_password(password or ""):
        raise ValidationError({"current_password": ["That password isn't right."]})


class AccountView(CsrfProtectedMixin, APIView):
    """Logged-in users only (the default permission), CSRF always checked."""


class ChangePasswordView(AccountView):
    """
    POST /api/auth/password/change/  {"current_password", "new_password"}

    Keeps this session logged in and ends all the others.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        user = request.user
        check_current_password(user, request.data.get("current_password"))
        new = request.data.get("new_password", "")
        try:
            validate_password(new, user=user)
        except DjangoValidationError as exc:
            raise ValidationError({"new_password": list(exc.messages)})

        user.set_password(new)
        user.save()

        # Each session stores a hash of the password it logged in with, and
        # Django logs a session out when that no longer matches. This updates
        # the hash for *this* session so you stay logged in here. It also
        # gives the session a new id, so move our session record along.
        old_key = request.session.session_key
        update_session_auth_hash(request, user)
        UserSession.objects.filter(session_key=old_key).update(session_key=request.session.session_key)
        end_sessions(user, keep_session_key=request.session.session_key)
        return Response({"detail": "Password updated. Other sessions were logged out."})


class ChangeEmailView(AccountView):
    """
    POST /api/auth/email/change/  {"email", "current_password"}

    Emails a code to the new address. Nothing changes until it's confirmed,
    so a typo can't lock you out.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email"

    def post(self, request):
        user = request.user
        check_current_password(user, request.data.get("current_password"))
        serializer = EmailOnlySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        if email == user.email:
            raise ValidationError({"email": ["That's already your email."]})
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError({"email": ["Another account uses this email."]})
        services.send_email_change_code(user, email)
        return Response({"email": email})


class ConfirmEmailChangeView(AccountView):
    """POST /api/auth/email/change/confirm/  {"code"} — switches to the new email."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "code"

    def post(self, request):
        user = request.user
        record = user.one_time_codes.filter(purpose=OneTimeCode.Purpose.CHANGE_EMAIL, used_at__isnull=True).first()
        if record is None or not record.is_usable:
            return detail("This code has expired. Start the change again.")
        if not record.verify(str(request.data.get("code", "")).strip()):
            return detail("That code isn't right.")

        old_email = user.email
        user.email = record.email
        user.email_verified = True
        try:
            with transaction.atomic():
                user.save(update_fields=["email", "email_verified"])
        except IntegrityError:
            return detail("Another account started using this email. Pick a different one.")

        # Tell the old address, in case this wasn't the account's owner.
        services.send(
            old_email,
            "Your T-Table email was changed",
            f"Hi {user.get_short_name()},\n\nYour T-Table login email is now {user.email}.\n"
            f"If you didn't make this change, reset your password right away.\n",
        )
        return Response({"user": MeSerializer(user).data})


class SessionListView(AccountView):
    """GET /api/auth/sessions/ — every device logged in to this account."""

    def get(self, request):
        current = request.session.session_key
        return Response({
            "sessions": [
                {
                    "id": s.pk,
                    "device": s.device,
                    "ip_address": s.ip_address,
                    "created_at": s.created_at,
                    "last_seen": s.last_seen,
                    "current": s.session_key == current,
                }
                for s in request.user.sessions.all()
            ]
        })


class SessionRevokeView(AccountView):
    """DELETE /api/auth/sessions/<id>/ — log that device out."""

    def delete(self, request, pk):
        # Filtering by request.user means you can only end your own sessions:
        # someone else's id simply isn't found (404, not "forbidden").
        entry = request.user.sessions.filter(pk=pk).first()
        if entry is None:
            return detail("Session not found.", status.HTTP_404_NOT_FOUND)
        if entry.session_key == request.session.session_key:
            return detail("That's this device. Use Log out instead.")
        Session.objects.filter(session_key=entry.session_key).delete()
        entry.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LogoutOthersView(AccountView):
    """POST /api/auth/sessions/logout-others/"""

    def post(self, request):
        end_sessions(request.user, keep_session_key=request.session.session_key)
        return Response(status=status.HTTP_204_NO_CONTENT)


class DisconnectProviderView(AccountView):
    """DELETE /api/auth/social/<provider>/ — unlink Google or GitHub."""

    def delete(self, request, provider):
        user = request.user
        account = user.social_accounts.filter(provider=provider).first()
        if account is None:
            return detail("That account isn't connected.", status.HTTP_404_NOT_FOUND)
        # Don't let someone remove their only way to log in.
        if not user.has_usable_password() and user.social_accounts.count() == 1:
            return detail("Set a password first, or you won't be able to log in.")
        account.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeleteAccountView(AccountView):
    """POST /api/auth/account/delete/  {"confirm": "delete my account", "current_password"}"""

    def post(self, request):
        user = request.user
        if str(request.data.get("confirm", "")).strip().lower() != DELETE_CONFIRMATION:
            raise ValidationError({"confirm": [f'Type "{DELETE_CONFIRMATION}" to confirm.']})
        check_current_password(user, request.data.get("current_password"))
        end_sessions(user)
        logout(request)
        user.delete()  # related rows (codes, sessions, linked accounts) cascade
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Two-factor authentication --------------------------------------------------

class TwoFactorSetupView(AccountView):
    """
    POST /api/auth/2fa/setup/

    Makes a new secret and returns it as a QR code for the authenticator app.
    The secret is only held in the session until /2fa/enable/ proves the app
    has it, so a half-finished setup can't lock anyone out.
    """

    def post(self, request):
        user = request.user
        if user.totp_enabled:
            return detail("Two-factor authentication is already on.")
        secret = pyotp.random_base32()
        request.session["totp_setup_secret"] = secret
        uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="T-Table")
        qr = segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#08090a", light="#ffffff")
        return Response({"secret": secret, "otpauth_uri": uri, "qr": qr})


class TwoFactorEnableView(AccountView):
    """POST /api/auth/2fa/enable/  {"code"} — returns 10 one-time recovery codes."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        user = request.user
        secret = request.session.get("totp_setup_secret")
        if not secret:
            return detail("Start the setup again.")
        user.totp_secret = secret
        if not services.verify_totp(user, str(request.data.get("code", ""))):
            user.refresh_from_db()
            return detail("That code didn't work. Check the time on your phone and try the newest code.")
        user.totp_enabled = True
        user.save(update_fields=["totp_secret", "totp_enabled", "totp_last_step"])
        del request.session["totp_setup_secret"]
        return Response({"recovery_codes": RecoveryCode.regenerate(user)})


class TwoFactorDisableView(AccountView):
    """POST /api/auth/2fa/disable/  {"code"} — an app code or a recovery code."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        user = request.user
        if not user.totp_enabled:
            return detail("Two-factor authentication is already off.")
        code = str(request.data.get("code", ""))
        if not (services.verify_totp(user, code) or RecoveryCode.use(user, code)):
            return detail("That code didn't work.")
        user.totp_enabled = False
        user.totp_secret = ""
        user.totp_last_step = None
        user.save(update_fields=["totp_enabled", "totp_secret", "totp_last_step"])
        user.recovery_codes.all().delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
