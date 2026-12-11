"""
"Sign in with Google / GitHub", written out by hand (the OAuth 2.0
authorization-code flow) so every step is visible:

1. start:    we send the browser to the provider with our client id, the
             address to come back to, and a random `state` we remember.
2. consent:  the person logs in at the provider and approves.
3. callback: the provider sends the browser back with a one-time `code` and
             the same `state`. We check `state` matches (so nobody can feed us a
             code from their own login: a CSRF attack on the callback).
4. exchange: our server swaps the code for an access token, sending our
             client secret, which never goes near the browser.
5. profile:  we use the token to ask who the person is: a permanent id and a
             verified email.
6. account:  we find or create the matching user and log them in.

Google also gets PKCE: we send a hash of a random "code verifier" at the start
and the verifier itself at the exchange, so a stolen code alone is useless.
"""

import base64
import hashlib
import secrets
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils.crypto import constant_time_compare

from . import services
from .models import SocialAccount

User = get_user_model()

HTTP_TIMEOUT = 10  # seconds; never wait forever on another company's server

PROVIDERS = {
    "github": {
        "name": "GitHub",
        "authorize_url": "https://github.com/login/oauth/authorize",
        "token_url": "https://github.com/login/oauth/access_token",
        # read:user for the profile, user:email to see private emails
        "scope": "read:user user:email",
        "pkce": False,
    },
    "google": {
        "name": "Google",
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "scope": "openid email profile",
        "pkce": True,
    },
}


class OAuthError(Exception):
    """Something went wrong; the message is shown to the person."""


def callback_url(provider):
    return f"{settings.SITE_URL}/auth/oauth/{provider}/callback/"


def safe_next(value, default="/app/index.html"):
    """Only same-site paths, so a link can't send people to another website."""
    if value and value.startswith("/") and not value.startswith("//") and not value.startswith("/\\"):
        return value
    return default


def error_page(request, provider, message, code=None, status=400):
    name = PROVIDERS.get(provider, {}).get("name", provider.title())
    return render(
        request,
        "auth/oauth-callback.html",
        {"error": message, "error_code": code, "provider": provider, "provider_name": name},
        status=status,
    )


# --- Step 1: send the browser to the provider ------------------------------------

def start(request, provider):
    """GET /auth/oauth/<provider>/start/?next=...&connect=1"""
    config = PROVIDERS.get(provider)
    credentials = settings.OAUTH_PROVIDERS.get(provider, {})
    if config is None:
        if provider == "apple":
            # Sign in with Apple needs a paid Apple Developer account, so it's not built yet.
            return error_page(request, provider, "Sign in with Apple isn't available yet. "
                              "Use Google, GitHub or your email instead.", code="not_configured")
        return error_page(request, provider, "Signing in with this provider isn't supported.", status=404)
    if not credentials.get("client_id"):
        return error_page(
            request, provider,
            f"Sign in with {config['name']} isn't set up on this server yet. "
            f"Add {provider.upper()}_CLIENT_ID and {provider.upper()}_CLIENT_SECRET to .env.",
            code="not_configured",
        )

    state = secrets.token_urlsafe(32)
    flow = {
        "provider": provider,
        "state": state,
        "next": safe_next(request.GET.get("next")),
        # "connect": link the provider to the logged-in user (from Settings)
        "connect": request.GET.get("connect") == "1" and request.user.is_authenticated,
    }
    params = {
        "client_id": credentials["client_id"],
        "redirect_uri": callback_url(provider),
        "scope": config["scope"],
        "state": state,
        "response_type": "code",
    }
    if config["pkce"]:
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        flow["code_verifier"] = verifier
        params.update(code_challenge=challenge, code_challenge_method="S256", prompt="select_account")

    request.session["oauth_flow"] = flow
    return redirect(f"{config['authorize_url']}?{urlencode(params)}")


# --- Steps 3 to 6: the provider sends the browser back ---------------------------

def callback(request, provider):
    """GET /auth/oauth/<provider>/callback/?code=...&state=..."""
    flow = request.session.pop("oauth_flow", None)
    if provider not in PROVIDERS:
        return error_page(request, provider, "Signing in with this provider isn't supported.", status=404)

    if request.GET.get("error"):
        # e.g. access_denied when the person clicks Cancel at the provider
        return error_page(
            request, provider,
            "The request was cancelled or not approved. No account changes were made.",
            code=request.GET["error"],
        )
    if not flow or flow["provider"] != provider or not constant_time_compare(
        flow["state"], request.GET.get("state", "")
    ):
        return error_page(request, provider, "This sign-in link expired or didn't start here. Try again.",
                          code="invalid_state")
    if not request.GET.get("code"):
        return error_page(request, provider, "The provider didn't send a code back. Try again.", code="no_code")

    try:
        token = exchange_code(provider, request.GET["code"], flow.get("code_verifier"))
        profile = fetch_profile(provider, token)
    except (OAuthError, requests.RequestException) as exc:
        message = str(exc) if isinstance(exc, OAuthError) else "We couldn't reach the provider. Try again."
        return error_page(request, provider, message, code="provider_error", status=502)

    if flow["connect"]:
        return connect_to_current_user(request, provider, profile)

    try:
        user = find_or_create_user(provider, profile)
    except OAuthError as exc:
        return error_page(request, provider, str(exc), code="account_error")

    if services.finish_login(request, user, remember=True) == "mfa_required":
        return redirect("/auth/login.html?" + urlencode({"mfa": 1, "next": flow["next"]}))
    return redirect(flow["next"])


def exchange_code(provider, code, code_verifier=None):
    """Step 4: swap the one-time code for an access token (server to server)."""
    credentials = settings.OAUTH_PROVIDERS[provider]
    data = {
        "client_id": credentials["client_id"],
        "client_secret": credentials["client_secret"],
        "code": code,
        "redirect_uri": callback_url(provider),
        "grant_type": "authorization_code",
    }
    if code_verifier:
        data["code_verifier"] = code_verifier
    response = requests.post(
        PROVIDERS[provider]["token_url"], data=data, headers={"Accept": "application/json"}, timeout=HTTP_TIMEOUT
    )
    payload = response.json() if response.content else {}
    if response.status_code != 200 or "access_token" not in payload:
        raise OAuthError("The provider rejected the sign-in. Try again.")
    return payload["access_token"]


def fetch_profile(provider, token):
    """Step 5: who is this? Returns {uid, email, email_verified, name}."""
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    if provider == "google":
        info = requests.get("https://openidconnect.googleapis.com/v1/userinfo", headers=headers,
                            timeout=HTTP_TIMEOUT).json()
        return {
            "uid": str(info["sub"]),
            "email": (info.get("email") or "").lower(),
            "email_verified": bool(info.get("email_verified")),
            "name": info.get("name") or "",
        }

    # GitHub: the profile's email may be hidden, so ask for the email list and
    # use the primary address, if GitHub has verified it.
    user = requests.get("https://api.github.com/user", headers=headers, timeout=HTTP_TIMEOUT).json()
    emails = requests.get("https://api.github.com/user/emails", headers=headers, timeout=HTTP_TIMEOUT).json()
    primary = next((e for e in emails if e.get("primary")), {}) if isinstance(emails, list) else {}
    return {
        "uid": str(user["id"]),
        "email": (primary.get("email") or "").lower(),
        "email_verified": bool(primary.get("verified")),
        "name": user.get("name") or user.get("login") or "",
    }


def find_or_create_user(provider, profile):
    """
    Step 6. In order:
    - this provider account was linked before: that user.
    - a user has the same email, and the provider says it's verified: link
      and use them. (Never link on an unverified email, or anyone could add
      your address to a provider account and get into yours.)
    - otherwise: a new user with no password (they can set one later).
    """
    linked = SocialAccount.objects.filter(provider=provider, uid=profile["uid"]).select_related("user").first()
    if linked:
        if not linked.user.is_active:
            raise OAuthError("This account has been deactivated.")
        return linked.user

    if not profile["email"] or not profile["email_verified"]:
        name = PROVIDERS[provider]["name"]
        raise OAuthError(f"Your {name} account has no verified email address. Verify one with {name}, "
                         f"or sign up with email instead.")

    with transaction.atomic():
        user = User.objects.filter(email__iexact=profile["email"]).first()
        if user is None:
            user = User.objects.create_user(
                email=profile["email"],
                password=None,  # no usable password; Settings lets them set one
                name=profile["name"] or profile["email"].split("@")[0],
                email_verified=True,
            )
        elif not user.is_active:
            raise OAuthError("This account has been deactivated.")
        else:
            if not user.email_verified:
                user.email_verified = True
                user.save(update_fields=["email_verified"])
        SocialAccount.objects.create(user=user, provider=provider, uid=profile["uid"], email=profile["email"])
    return user


def connect_to_current_user(request, provider, profile):
    """Linking from Settings while logged in."""
    if not request.user.is_authenticated:
        return redirect("/auth/login.html")
    existing = SocialAccount.objects.filter(provider=provider, uid=profile["uid"]).first()
    if existing and existing.user_id != request.user.pk:
        return error_page(request, provider, "That account is already connected to a different T-Table account.",
                          code="already_linked")
    if existing is None:
        try:
            SocialAccount.objects.create(user=request.user, provider=provider, uid=profile["uid"],
                                         email=profile["email"])
        except IntegrityError:
            return error_page(request, provider, "You already have a different account connected. "
                              "Disconnect it first.", code="already_linked")
    return redirect("/app/settings.html#connected")
