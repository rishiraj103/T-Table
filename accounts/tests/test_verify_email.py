"""Step 5: the 6-digit email verification code."""

from datetime import timedelta

from django.core import mail
from django.utils import timezone

from accounts.models import OneTimeCode, User

from .helpers import PASSWORD, AuthTestCase


class VerifyEmailTests(AuthTestCase):
    def signup(self):
        response = self.post("/api/auth/signup/", {"name": "Sam Lee", "email": "sam@example.com",
                                                   "password": PASSWORD})
        self.assertEqual(response.status_code, 201)
        return User.objects.get(email="sam@example.com")

    def test_signup_emails_a_code_and_starts_unverified(self):
        user = self.signup()
        self.assertFalse(user.email_verified)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.last_email().to, ["sam@example.com"])
        code = self.code_from_last_email()
        # Only a keyed hash is stored, never the code.
        record = user.one_time_codes.get()
        self.assertNotIn(code, record.code_hash)

    def test_correct_code_verifies(self):
        self.signup()
        response = self.post("/api/auth/verify-email/", {"code": self.code_from_last_email()})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.get(email="sam@example.com").email_verified)
        # The code can't be used again.
        self.assertIsNotNone(OneTimeCode.objects.get().used_at)

    def test_wrong_code_counts_attempts_then_locks(self):
        self.signup()
        code = self.code_from_last_email()
        wrong = "000000" if code != "000000" else "111111"
        for left in [4, 3, 2, 1]:
            response = self.post("/api/auth/verify-email/", {"code": wrong})
            self.assertEqual(response.status_code, 400)
            self.assertIn(f"{left} attempt", response.data["detail"])
        self.post("/api/auth/verify-email/", {"code": wrong})
        # Five wrong guesses: even the right code is now refused.
        response = self.post("/api/auth/verify-email/", {"code": code})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.get(email="sam@example.com").email_verified)

    def test_expired_code_is_refused(self):
        self.signup()
        code = self.code_from_last_email()
        OneTimeCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        response = self.post("/api/auth/verify-email/", {"code": code})
        self.assertEqual(response.status_code, 400)
        self.assertIn("expired", response.data["detail"])

    def test_resend_has_a_cooldown_and_replaces_the_old_code(self):
        self.signup()
        old_code = self.code_from_last_email()
        self.assertEqual(self.post("/api/auth/verify-email/resend/").status_code, 429)

        OneTimeCode.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        response = self.post("/api/auth/verify-email/resend/")
        self.assertEqual(response.status_code, 200)
        new_code = self.code_from_last_email()
        if new_code != old_code:  # 1 in a million they match
            self.assertEqual(self.post("/api/auth/verify-email/", {"code": old_code}).status_code, 400)
        self.assertEqual(self.post("/api/auth/verify-email/", {"code": new_code}).status_code, 200)

    def test_requires_login(self):
        self.assertEqual(self.post("/api/auth/verify-email/", {"code": "123456"}).status_code, 403)
