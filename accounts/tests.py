from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from .models import User

SIGNUP_URL = reverse("accounts:signup")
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
