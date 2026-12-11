from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.shortcuts import redirect, render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.views.decorators.csrf import ensure_csrf_cookie

from accounts.models import SocialAccount

# The folders under /templates that hold public pages. A request for
# /auth/login.html renders templates/auth/login.html, and so on, which keeps the
# pages' existing relative links (e.g. href="signup.html") working unchanged.
PAGE_SECTIONS = {"auth", "app"}

# Auth pages that make no sense once you're logged in.
LOGGED_OUT_ONLY = {"login", "signup"}


def home(request):
    return render(request, "index.html")


def access_redirect(request, section, name):
    """
    Decide whether this visitor may see this page. Checked on the server, so
    the page's HTML is never sent to someone who shouldn't see it; hiding
    things with JavaScript alone would not be protection.
    """
    user = request.user
    if section == "app":
        if not user.is_authenticated:
            # -> /auth/login.html?next=/app/settings.html
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not user.email_verified:
            return redirect("/auth/verify-email.html")
    elif name == "verify-email":
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if user.email_verified:
            return redirect("/app/index.html")
    elif name in LOGGED_OUT_ONLY and user.is_authenticated and user.email_verified:
        # ...but ?mfa=1 and the like only happen while logged out anyway.
        return redirect("/app/index.html")
    return None


def settings_context(request):
    user = request.user
    linked = {a.provider: a for a in user.social_accounts.all()}
    return {
        "user_sessions": user.sessions.all(),
        "current_session_key": request.session.session_key,
        "providers": [
            {
                "id": provider,
                "name": label,
                "account": linked.get(provider),
                "configured": bool(settings.OAUTH_PROVIDERS.get(provider, {}).get("client_id")),
            }
            for provider, label in SocialAccount.Provider.choices
        ],
        "has_password": user.has_usable_password(),
    }


# ensure_csrf_cookie makes sure the browser has a `csrftoken` cookie. The pages'
# JavaScript copies it into an X-CSRFToken header on every POST to the API;
# another website can't read our cookies, so it can't forge that header.
@ensure_csrf_cookie
def page(request, section, name):
    if section not in PAGE_SECTIONS:
        raise Http404
    template_name = f"{section}/{name}.html"
    try:
        get_template(template_name)
    except TemplateDoesNotExist:
        raise Http404

    response = access_redirect(request, section, name)
    if response:
        return response

    context = settings_context(request) if (section, name) == ("app", "settings") else {}
    return render(request, template_name, context)


def not_found(request, exception=None):
    return render(request, "404.html", status=404)
