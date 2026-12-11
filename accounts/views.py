from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .serializers import LoginSerializer, SignupSerializer, UserSerializer

REMEMBER_ME_SECONDS = 60 * 60 * 24 * 30  # "Keep me signed in for 30 days"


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


class LoginView(CsrfProtectedMixin, APIView):
    """
    POST /api/auth/login/  {"email", "password", "remember"}

    200: logged in; the response has the user.
    400: wrong email or password (one message for both, see below).
    403: missing or wrong CSRF token.
    429: too many attempts from this IP address; try again later.
    """

    permission_classes = [AllowAny]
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
            return Response(
                {"detail": "Incorrect email or password."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # login() stores the user's id in the session and gives the session a
        # new id ("rotating" it), so a session id an attacker planted before
        # login is useless afterwards. It also rotates the CSRF token.
        login(request, user)

        # remember=False: the cookie is deleted when the browser closes.
        request.session.set_expiry(REMEMBER_ME_SECONDS if data["remember"] else 0)

        return Response({"user": UserSerializer(user).data})


class LogoutView(CsrfProtectedMixin, APIView):
    """
    POST /api/auth/logout/

    204: logged out (also when you weren't logged in).

    A POST, not a GET: with GET, any page or <img> tag could log you out.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        # logout() deletes the session row from the database and clears the
        # cookie's data, so the old session id stops working everywhere.
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)
