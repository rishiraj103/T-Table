from datetime import timedelta

from django.utils import timezone

from .models import UserSession
from .signals import client_ip

TOUCH_EVERY = timedelta(minutes=1)


class SessionActivityMiddleware:
    """
    Updates "last active" for the current session in the Settings list.

    It also re-creates the list entry for a session that's missing one (e.g. a
    login from before this feature), so every live session can be seen and
    revoked.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        key = request.session.session_key if hasattr(request, "session") else None
        if user is not None and user.is_authenticated and key:
            now = timezone.now()
            entry = UserSession.objects.filter(session_key=key).first()
            if entry is None:
                UserSession.objects.create(
                    user=user,
                    session_key=key,
                    user_agent=request.META.get("HTTP_USER_AGENT", "")[:300],
                    ip_address=client_ip(request),
                )
            elif now - entry.last_seen > TOUCH_EVERY:
                entry.last_seen = now
                entry.save(update_fields=["last_seen"])
        return response
