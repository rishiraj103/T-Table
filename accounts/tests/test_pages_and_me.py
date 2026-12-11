"""Step 4: app pages need a logged-in, verified user; /api/auth/me/."""

from accounts.models import User

from .helpers import AuthTestCase


class PageAccessTests(AuthTestCase):
    def test_app_pages_redirect_logged_out_visitors_to_login(self):
        response = self.client.get("/app/settings.html")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/auth/login.html?next=/app/settings.html")

    def test_app_pages_show_the_logged_in_user(self):
        self.client.force_login(self.user)
        response = self.client.get("/app/index.html")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "alex@example.com")
        self.assertContains(response, "Alex Rivera")
        self.assertContains(response, ">AR<")

    def test_user_details_are_html_escaped(self):
        self.user.name = "<script>alert(1)</script>"
        self.user.save()
        self.client.force_login(self.user)
        response = self.client.get("/app/index.html")
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;")

    def test_unverified_users_are_sent_to_verify_email(self):
        self.user.email_verified = False
        self.user.save()
        self.client.force_login(self.user)
        response = self.client.get("/app/index.html")
        self.assertRedirects(response, "/auth/verify-email.html", fetch_redirect_response=False)

    def test_verify_page_needs_login_and_skips_verified_users(self):
        self.assertEqual(self.client.get("/auth/verify-email.html").status_code, 302)
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get("/auth/verify-email.html"), "/app/index.html",
                             fetch_redirect_response=False)

    def test_login_and_signup_pages_redirect_logged_in_users(self):
        self.client.force_login(self.user)
        for url in ["/auth/login.html", "/auth/signup.html"]:
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), "/app/index.html", fetch_redirect_response=False)

    def test_public_pages_stay_public(self):
        for url in ["/", "/auth/login.html", "/auth/signup.html", "/auth/forgot-password.html",
                    "/auth/check-email.html", "/auth/reset-password.html", "/auth/magic-link.html"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_unknown_pages_404(self):
        self.assertEqual(self.client.get("/app/nope.html").status_code, 404)


class MeTests(AuthTestCase):
    def test_requires_login(self):
        # DRF answers 403 rather than 401 for session auth, because there's no
        # WWW-Authenticate challenge a browser could respond to.
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 403)

    def test_returns_the_user_without_secrets(self):
        self.client.force_login(self.user)
        data = self.client.get("/api/auth/me/").data["user"]
        self.assertEqual(data["email"], "alex@example.com")
        self.assertEqual(data["initials"], "AR")
        self.assertTrue(data["has_password"])
        for secret in ["password", "totp_secret"]:
            self.assertNotIn(secret, data)

    def test_update_name(self):
        self.client.force_login(self.user)
        response = self.client.patch("/api/auth/me/", {"name": "  Sam  Lee "}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["name"], "Sam Lee")
        self.assertEqual(response.data["user"]["initials"], "SL")

    def test_cannot_change_email_or_flags_through_me(self):
        self.client.force_login(self.user)
        self.client.patch("/api/auth/me/", {"email": "x@example.com", "email_verified": False,
                                            "totp_enabled": True}, format="json")
        user = User.objects.get(pk=self.user.pk)
        self.assertEqual(user.email, "alex@example.com")
        self.assertTrue(user.email_verified)
        self.assertFalse(user.totp_enabled)
