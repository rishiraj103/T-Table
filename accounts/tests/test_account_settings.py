"""Step 8: the Settings page's security API."""

import time

import pyotp
from django.contrib.sessions.models import Session
from rest_framework.test import APIClient

from accounts.models import RecoveryCode, SocialAccount, User, UserSession

from .helpers import PASSWORD, AuthTestCase


class LoggedInTestCase(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.other_device = APIClient()
        self.other_device.force_login(self.user)

    def other_device_logged_in(self):
        return self.other_device.get("/api/auth/me/").status_code == 200


class ChangePasswordTests(LoggedInTestCase):
    URL = "/api/auth/password/change/"

    def test_changes_password_keeps_this_session_ends_others(self):
        response = self.post(self.URL, {"current_password": PASSWORD, "new_password": "new-harbour-77"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password("new-harbour-77"))
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
        self.assertFalse(self.other_device_logged_in())
        self.assertEqual(self.user.sessions.count(), 1)

    def test_wrong_current_password(self):
        response = self.post(self.URL, {"current_password": "nope", "new_password": "new-harbour-77"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_password", response.data)

    def test_weak_new_password(self):
        response = self.post(self.URL, {"current_password": PASSWORD, "new_password": "12345678"})
        self.assertIn("new_password", response.data)

    def test_social_only_user_can_set_a_first_password(self):
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)
        response = self.post(self.URL, {"new_password": "new-harbour-77"})
        self.assertEqual(response.status_code, 200)


class ChangeEmailTests(LoggedInTestCase):
    def test_two_step_change(self):
        response = self.post("/api/auth/email/change/", {"email": "New@Example.com", "current_password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.last_email().to, ["new@example.com"])
        # Nothing changes until the code is confirmed.
        self.assertEqual(User.objects.get(pk=self.user.pk).email, "alex@example.com")

        response = self.post("/api/auth/email/change/confirm/", {"code": self.code_from_last_email()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.get(pk=self.user.pk).email, "new@example.com")
        # The old address is told about it.
        self.assertEqual(self.last_email().to, ["alex@example.com"])

    def test_refuses_taken_email_and_wrong_password(self):
        User.objects.create_user(email="taken@example.com", password=PASSWORD, name="T")
        taken = self.post("/api/auth/email/change/", {"email": "taken@example.com", "current_password": PASSWORD})
        self.assertIn("email", taken.data)
        wrong = self.post("/api/auth/email/change/", {"email": "x@example.com", "current_password": "nope"})
        self.assertIn("current_password", wrong.data)


class SessionTests(LoggedInTestCase):
    def test_lists_sessions_and_marks_current(self):
        sessions = self.client.get("/api/auth/sessions/").data["sessions"]
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sum(s["current"] for s in sessions), 1)

    def test_revoke_another_session(self):
        other = UserSession.objects.exclude(session_key=self.client.session.session_key).get()
        response = self.client.delete(f"/api/auth/sessions/{other.pk}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(self.other_device_logged_in())

    def test_cannot_revoke_current_or_someone_elses(self):
        current = UserSession.objects.get(session_key=self.client.session.session_key)
        self.assertEqual(self.client.delete(f"/api/auth/sessions/{current.pk}/").status_code, 400)

        stranger = User.objects.create_user(email="s@example.com", password=PASSWORD, name="S")
        stranger_client = APIClient()
        stranger_client.force_login(stranger)
        theirs = stranger.sessions.get()
        self.assertEqual(self.client.delete(f"/api/auth/sessions/{theirs.pk}/").status_code, 404)
        self.assertEqual(stranger_client.get("/api/auth/me/").status_code, 200)

    def test_logout_others(self):
        self.assertEqual(self.post("/api/auth/sessions/logout-others/").status_code, 204)
        self.assertFalse(self.other_device_logged_in())
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)

    def test_logout_removes_session_record(self):
        self.post("/api/auth/logout/")
        self.assertEqual(self.user.sessions.count(), 1)


class DisconnectTests(LoggedInTestCase):
    def test_disconnect(self):
        SocialAccount.objects.create(user=self.user, provider="github", uid="1")
        self.assertEqual(self.client.delete("/api/auth/social/github/").status_code, 204)
        self.assertFalse(SocialAccount.objects.exists())

    def test_cannot_remove_only_way_to_log_in(self):
        SocialAccount.objects.create(user=self.user, provider="github", uid="1")
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)
        self.assertEqual(self.client.delete("/api/auth/social/github/").status_code, 400)


class DeleteAccountTests(LoggedInTestCase):
    URL = "/api/auth/account/delete/"

    def test_needs_confirmation_text_and_password(self):
        self.assertIn("confirm", self.post(self.URL, {"confirm": "yes", "current_password": PASSWORD}).data)
        self.assertIn("current_password",
                      self.post(self.URL, {"confirm": "delete my account", "current_password": "x"}).data)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_deletes_everything(self):
        response = self.post(self.URL, {"confirm": "Delete my account", "current_password": PASSWORD})
        self.assertEqual(response.status_code, 204)
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertEqual(Session.objects.count(), 0)
        self.assertFalse(self.other_device_logged_in())


class TwoFactorTests(LoggedInTestCase):
    def enable(self):
        secret = self.post("/api/auth/2fa/setup/").data["secret"]
        response = self.post("/api/auth/2fa/enable/", {"code": pyotp.TOTP(secret).now()})
        self.assertEqual(response.status_code, 200)
        return secret, response.data["recovery_codes"]

    def log_in_again(self):
        self.client.logout()
        response = self.post("/api/auth/login/", {"email": "alex@example.com", "password": PASSWORD})
        self.assertEqual(response.data, {"mfa_required": True})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_setup_returns_qr_and_needs_a_valid_code(self):
        data = self.post("/api/auth/2fa/setup/").data
        self.assertTrue(data["qr"].startswith("data:image/svg+xml"))
        self.assertIn("otpauth://totp/T-Table", data["otpauth_uri"])
        self.assertEqual(self.post("/api/auth/2fa/enable/", {"code": "000000"}).status_code, 400)
        self.assertFalse(User.objects.get(pk=self.user.pk).totp_enabled)

    def test_login_needs_code_after_password(self):
        secret, _ = self.enable()
        self.log_in_again()
        self.assertEqual(self.post("/api/auth/login/2fa/", {"code": "000000"}).status_code, 400)
        # Use the next time step: the setup already used the current one.
        code = pyotp.TOTP(secret).at(time.time() + 30)
        response = self.post("/api/auth/login/2fa/", {"code": code})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_a_code_cannot_be_used_twice(self):
        secret, _ = self.enable()
        self.log_in_again()
        code = pyotp.TOTP(secret).at(time.time() + 30)
        self.assertEqual(self.post("/api/auth/login/2fa/", {"code": code}).status_code, 200)
        self.log_in_again()
        self.assertEqual(self.post("/api/auth/login/2fa/", {"code": code}).status_code, 400)

    def test_recovery_code_works_once(self):
        _, codes = self.enable()
        self.assertEqual(len(codes), 10)
        self.log_in_again()
        self.assertEqual(self.post("/api/auth/login/2fa/", {"code": codes[0].upper()}).status_code, 200)
        self.log_in_again()
        self.assertEqual(self.post("/api/auth/login/2fa/", {"code": codes[0]}).status_code, 400)
        self.assertEqual(RecoveryCode.objects.filter(used_at__isnull=True).count(), 9)

    def test_2fa_step_without_password_step_fails(self):
        self.client.logout()
        self.assertEqual(self.post("/api/auth/login/2fa/", {"code": "123456"}).status_code, 401)

    def test_disable(self):
        _, codes = self.enable()
        self.assertEqual(self.post("/api/auth/2fa/disable/", {"code": "000000"}).status_code, 400)
        self.assertEqual(self.post("/api/auth/2fa/disable/", {"code": codes[1]}).status_code, 204)
        user = User.objects.get(pk=self.user.pk)
        self.assertFalse(user.totp_enabled)
        self.assertEqual(user.totp_secret, "")
        self.assertFalse(RecoveryCode.objects.exists())
