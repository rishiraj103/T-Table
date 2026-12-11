"""Step 6: forgot/reset password and magic-link login."""

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from django.contrib.sessions.models import Session
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import OneTimeCode, User

from .helpers import PASSWORD, AuthTestCase


def query(url):
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


class ForgotAndResetTests(AuthTestCase):
    def request_reset(self):
        self.assertEqual(self.post("/api/auth/password/forgot/", {"email": "ALEX@example.com"}).status_code, 200)
        return query(self.link_from_last_email())

    def test_same_answer_for_unknown_email_and_no_email_sent(self):
        known = self.post("/api/auth/password/forgot/", {"email": "alex@example.com"})
        unknown = self.post("/api/auth/password/forgot/", {"email": "nobody@example.com"})
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(len(mail.outbox), 1)

    def test_reset_changes_password_and_logs_out_everywhere(self):
        other_device = APIClient()
        other_device.force_login(self.user)
        self.client.force_login(self.user)  # creates a session record too
        self.client.get("/app/index.html")
        other_device.get("/app/index.html")
        self.client.logout()

        link = self.request_reset()
        check = self.post("/api/auth/password/reset/check/", link)
        self.assertEqual(check.data["email"], "alex@example.com")

        response = self.post("/api/auth/password/reset/", {**link, "password": "new-harbour-77"})
        self.assertEqual(response.status_code, 200)
        user = User.objects.get(pk=self.user.pk)
        self.assertTrue(user.check_password("new-harbour-77"))
        self.assertEqual(Session.objects.count(), 0)
        self.assertEqual(other_device.get("/api/auth/me/").status_code, 403)

    def test_link_works_only_once(self):
        link = self.request_reset()
        self.post("/api/auth/password/reset/", {**link, "password": "new-harbour-77"})
        again = self.post("/api/auth/password/reset/", {**link, "password": "other-harbour-88"})
        self.assertEqual(again.status_code, 400)

    def test_bad_link_and_weak_password_are_refused(self):
        link = self.request_reset()
        self.assertEqual(self.post("/api/auth/password/reset/check/", {**link, "token": "nope"}).status_code, 400)
        self.assertEqual(self.post("/api/auth/password/reset/check/", {"uid": "!!", "token": "x"}).status_code, 400)
        weak = self.post("/api/auth/password/reset/", {**link, "password": "password"})
        self.assertEqual(weak.status_code, 400)
        self.assertIn("password", weak.data)
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password(PASSWORD))


class MagicLinkTests(AuthTestCase):
    def request_link(self, email="alex@example.com"):
        return self.post("/api/auth/magic-link/", {"email": email})

    def token(self):
        return query(self.link_from_last_email())["token"]

    def test_logs_in_once(self):
        self.request_link()
        token = self.token()
        response = self.post("/api/auth/magic-link/login/", {"token": token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

        self.client.logout()
        self.assertEqual(self.post("/api/auth/magic-link/login/", {"token": token}).status_code, 400)

    def test_unknown_email_gets_same_answer(self):
        self.assertEqual(self.request_link("nobody@example.com").data, self.request_link().data)
        self.assertEqual(len(mail.outbox), 1)

    def test_expired_and_fake_tokens_fail(self):
        self.request_link()
        token = self.token()
        OneTimeCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.post("/api/auth/magic-link/login/", {"token": token}).status_code, 400)
        self.assertEqual(self.post("/api/auth/magic-link/login/", {"token": "made-up"}).status_code, 400)

    def test_newer_link_cancels_older(self):
        self.request_link()
        first = self.token()
        self.request_link()
        self.assertEqual(self.post("/api/auth/magic-link/login/", {"token": first}).status_code, 400)
        self.assertEqual(self.post("/api/auth/magic-link/login/", {"token": self.token()}).status_code, 200)

    def test_marks_email_verified(self):
        self.user.email_verified = False
        self.user.save()
        self.request_link()
        self.post("/api/auth/magic-link/login/", {"token": self.token()})
        self.assertTrue(User.objects.get(pk=self.user.pk).email_verified)
