from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User
from accounts.services import REMEMBER_ME_SECONDS

SIGNUP_URL = reverse("accounts:signup")
LOGIN_URL = reverse("accounts:login")
LOGOUT_URL = reverse("accounts:logout")
VALID = {"name": "Alex Rivera", "email": "alex@example.com", "password": "sunrise-walk-42"}


class SignupTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def post(self, **overrides):
        return self.client.post(SIGNUP_URL, {**VALID, **overrides}, format="json")

    def test_creates_user_and_logs_in(self):
        response = self.post()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["user"]["email"], "alex@example.com")
        self.assertEqual(response.data["user"]["name"], "Alex Rivera")
        self.assertNotIn("password", response.data["user"])

        user = User.objects.get(email="alex@example.com")
        # Stored hashed with Argon2, never as plain text.
        self.assertTrue(user.password.startswith("argon2"))
        self.assertTrue(user.check_password("sunrise-walk-42"))
        # A session was started for the new user.
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_normalizes_email_and_name(self):
        response = self.post(email="  Alex@Example.COM ", name="  Alex   Rivera ")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["user"]["email"], "alex@example.com")
        self.assertEqual(response.data["user"]["name"], "Alex Rivera")

    def test_rejects_duplicate_email_case_insensitively(self):
        User.objects.create_user(email="alex@example.com", password="x-unused-pass-1", name="Alex")
        response = self.post(email="ALEX@example.com")
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)
        self.assertEqual(User.objects.count(), 1)

    def test_rejects_weak_passwords(self):
        for password in ["short1", "password123", "12345678901", "alexrivera1"]:
            with self.subTest(password=password):
                response = self.post(password=password)
                self.assertEqual(response.status_code, 400)
                self.assertIn("password", response.data)
        self.assertFalse(User.objects.exists())

    def test_requires_all_fields(self):
        response = self.client.post(SIGNUP_URL, {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"name", "email", "password"})

    def test_rejects_invalid_email(self):
        response = self.post(email="not-an-email")
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)

    def test_blank_name_rejected(self):
        response = self.post(name="   ")
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

    def test_requires_csrf_token(self):
        # The test client skips CSRF checks unless asked; a real browser doesn't.
        client = APIClient(enforce_csrf_checks=True)
        response = client.post(SIGNUP_URL, VALID, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.exists())

    def test_accepts_valid_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        client.get("/auth/signup.html")  # the page sets the csrftoken cookie
        token = client.cookies["csrftoken"].value
        response = client.post(SIGNUP_URL, VALID, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 201)

    def test_only_post_allowed(self):
        self.assertEqual(self.client.get(SIGNUP_URL).status_code, 405)


class LoginTests(TestCase):
    PASSWORD = "sunrise-walk-42"

    def setUp(self):
        cache.clear()  # throttle counters live in the cache
        self.client = APIClient()
        self.user = User.objects.create_user(email="alex@example.com", password=self.PASSWORD, name="Alex Rivera")

    def login(self, **overrides):
        body = {"email": "alex@example.com", "password": self.PASSWORD, **overrides}
        return self.client.post(LOGIN_URL, body, format="json")

    def test_logs_in(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["email"], "alex@example.com")
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.last_login)

    def test_email_is_case_insensitive(self):
        self.assertEqual(self.login(email="  ALEX@Example.com ").status_code, 200)

    def test_wrong_password_and_unknown_email_look_the_same(self):
        wrong_password = self.login(password="not-the-password")
        unknown_email = self.login(email="nobody@example.com")
        self.assertEqual(wrong_password.status_code, 400)
        self.assertEqual(unknown_email.status_code, 400)
        self.assertEqual(wrong_password.data, unknown_email.data)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_deactivated_account_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.login().status_code, 400)

    def test_remember_me_sets_30_day_session(self):
        self.login(remember=True)
        self.assertEqual(self.client.session.get_expiry_age(), REMEMBER_ME_SECONDS)
        self.assertFalse(self.client.session.get_expire_at_browser_close())

    def test_without_remember_me_session_ends_with_browser(self):
        self.login(remember=False)
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_session_id_changes_on_login(self):
        self.client.get("/auth/login.html")
        self.client.session.save()
        before = self.client.session.session_key
        self.login()
        self.assertNotEqual(self.client.session.session_key, before)

    def test_requires_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        response = client.post(LOGIN_URL, {"email": "alex@example.com", "password": self.PASSWORD}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_missing_fields(self):
        response = self.client.post(LOGIN_URL, {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"email", "password"})

    def test_too_many_attempts_are_throttled(self):
        for _ in range(10):
            self.assertEqual(self.login(password="wrong-guess").status_code, 400)
        # The 11th attempt in a minute is refused, even with the right password.
        self.assertEqual(self.login().status_code, 429)


class LogoutTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email="alex@example.com", password="sunrise-walk-42", name="Alex")

    def test_logs_out(self):
        self.client.force_login(self.user)
        old_key = self.client.session.session_key
        response = self.client.post(LOGOUT_URL)
        self.assertEqual(response.status_code, 204)
        self.assertNotIn("_auth_user_id", self.client.session)
        # The old session row is gone from the database.
        self.assertFalse(Session.objects.filter(session_key=old_key).exists())

    def test_logout_when_not_logged_in(self):
        self.assertEqual(self.client.post(LOGOUT_URL).status_code, 204)

    def test_get_is_not_allowed(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(LOGOUT_URL).status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)

    def test_requires_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(LOGOUT_URL).status_code, 403)
        self.assertIn("_auth_user_id", client.session)
