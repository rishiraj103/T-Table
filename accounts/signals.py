"""Keep the UserSession list in step with logins and logouts."""

from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver

from .models import UserSession


def client_ip(request):
    # REMOTE_ADDR is the address that connected to us. Behind a proxy (in
    # production) the real one is in X-Forwarded-For, but that header can be
    # faked by clients, so only trust it once a proxy is configured.
    return request.META.get("REMOTE_ADDR") or None


@receiver(user_logged_in)
def record_session(sender, request, user, **kwargs):
    if request is None or not request.session.session_key:
        return
    UserSession.objects.update_or_create(
        session_key=request.session.session_key,
        defaults={
            "user": user,
            "user_agent": request.META.get("HTTP_USER_AGENT", "")[:300],
            "ip_address": client_ip(request),
        },
    )


@receiver(user_logged_out)
def forget_session(sender, request, user, **kwargs):
    if request is not None and request.session.session_key:
        UserSession.objects.filter(session_key=request.session.session_key).delete()
