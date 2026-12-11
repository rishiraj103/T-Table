"""
Building blocks shared by the auth views: sending codes and links by email,
and finishing a login (which may first need a two-factor code).
"""

import time
from datetime import timedelta

import pyotp
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .models import OneTimeCode

REMEMBER_ME_SECONDS = 60 * 60 * 24 * 30  # "Keep me signed in for 30 days"
VERIFY_CODE_LIFETIME = timedelta(minutes=15)
MAGIC_LINK_LIFETIME = timedelta(minutes=30)
MFA_PENDING_SECONDS = 5 * 60  # time allowed to type the 2FA code after the password


def site_url(path):
    return settings.SITE_URL + path


def send(to, subject, body):
    # In development EMAIL_BACKEND prints this to the runserver terminal.
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to])


# --- Email codes and links ----------------------------------------------------

def send_verification_code(user):
    _, code = OneTimeCode.issue(user, OneTimeCode.Purpose.VERIFY_EMAIL, user.email, VERIFY_CODE_LIFETIME)
    send(
        user.email,
        f"{code} is your T-Table verification code",
        f"Hi {user.get_short_name()},\n\n"
        f"Your verification code is: {code}\n\n"
        f"It expires in 15 minutes. If you didn't create a T-Table account, you can ignore this email.\n",
    )


def send_email_change_code(user, new_email):
    _, code = OneTimeCode.issue(user, OneTimeCode.Purpose.CHANGE_EMAIL, new_email, VERIFY_CODE_LIFETIME)
    send(
        new_email,
        f"{code} is your T-Table code to confirm this email",
        f"Hi {user.get_short_name()},\n\n"
        f"Enter this code in T-Table to make {new_email} your login email: {code}\n\n"
        f"It expires in 15 minutes. If you didn't ask for this, you can ignore this email.\n",
    )


def send_magic_link(user):
    _, token = OneTimeCode.issue(user, OneTimeCode.Purpose.MAGIC_LINK, user.email, MAGIC_LINK_LIFETIME, link=True)
    send(
        user.email,
        "Your T-Table login link",
        f"Hi {user.get_short_name()},\n\n"
        f"Click to log in to T-Table:\n{site_url('/auth/magic-link.html?token=' + token)}\n\n"
        f"The link works once and expires in 30 minutes. If you didn't ask for it, you can ignore this email.\n",
    )


def send_password_reset(user):
    # Django's reset tokens are stateless: they're a signature over the user's
    # id, password hash, last login and email plus a timestamp. Once the
    # password changes, the signature no longer matches, so each link works
    # only once, and it expires after PASSWORD_RESET_TIMEOUT.
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    send(
        user.email,
        "Reset your T-Table password",
        f"Hi {user.get_short_name()},\n\n"
        f"Click to choose a new password:\n{site_url(f'/auth/reset-password.html?uid={uid}&token={token}')}\n\n"
        f"The link expires in 30 minutes. If you didn't ask for it, you can ignore this email.\n",
    )


# --- Finishing a login --------------------------------------------------------

def finish_login(request, user, remember=False):
    """
    Log the user in, or, if they use two-factor authentication, remember who
    they are and wait for the code. Every way of logging in (password, magic
    link, Google, GitHub) goes through here, so none of them skips 2FA.

    Returns "mfa_required" or "logged_in".
    """
    if user.totp_enabled:
        request.session["mfa_pending"] = {
            "user_id": user.pk,
            "remember": bool(remember),
            "started": int(time.time()),
        }
        return "mfa_required"

    # login() needs a backend name when the user didn't come from
    # authenticate(), e.g. after a magic link or Google sign-in.
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session.set_expiry(REMEMBER_ME_SECONDS if remember else 0)
    return "logged_in"


def verify_totp(user, code):
    """
    Check an authenticator-app code. Codes change every 30 seconds; one step
    either side is accepted for clock drift, and a step that was already used
    is refused so an overheard code can't be replayed.
    """
    code = "".join(code.split())
    if not (user.totp_secret and code.isdigit() and len(code) == 6):
        return False
    totp = pyotp.TOTP(user.totp_secret)
    now_step = int(time.time()) // 30
    for step in (now_step - 1, now_step, now_step + 1):
        if user.totp_last_step is not None and step <= user.totp_last_step:
            continue
        if totp.verify(code, for_time=step * 30):
            user.totp_last_step = step
            user.save(update_fields=["totp_last_step"])
            return True
    return False
