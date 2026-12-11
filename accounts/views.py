from django.contrib.auth import login
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import SignupSerializer, UserSerializer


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


@api_view(["GET"])
@permission_classes([AllowAny])  # opts out of the default IsAuthenticated
def health(request):
    """GET /api/health/ — a quick check that the API is up."""
    return Response({"status": "ok"})


class SignupView(CsrfProtectedMixin, APIView):
    """
    POST /api/auth/signup/  {"name", "email", "password"}

    201: the account was created and the visitor is now logged in.
    400: validation errors, keyed by field, e.g. {"email": ["..."]}.
    403: missing or wrong CSRF token.
    """

    permission_classes = [AllowAny]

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

        # Start a session: Django stores it in the django_session table and
        # sends its id to the browser in the httpOnly `sessionid` cookie.
        login(request, user)

        return Response({"user": UserSerializer(user).data}, status=status.HTTP_201_CREATED)
