"""
Step 7: Google/GitHub sign-in. The providers' servers are replaced with fakes
(unittest.mock), so these tests run offline and check our side of the flow.
"""

from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.test import override_settings

from accounts.models import SocialAccount, User

from .helpers import AuthTestCase

PROVIDERS = {
    "github": {"client_id": "gh-id", "client_secret": "gh-secret"},
    "google": {"client_id": "g-id", "client_secret": "g-secret"},
}


class FakeResponse:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.content = data, status, b"x"

    def json(self):
        return self._data


def fake_github(uid=42, email="alex@example.com", verified=True, name="Alex R"):
    def get(url, **kwargs):
        if url.endswith("/user/emails"):
            return FakeResponse([{"email": email, "primary": True, "verified": verified}])
        return FakeResponse({"id": uid, "login": "alexr", "name": name})
    return get


@override_settings(OAUTH_PROVIDERS=PROVIDERS)
class OAuthTests(AuthTestCase):
    def start(self, provider="github", query=""):
        response = self.client.get(f"/auth/oauth/{provider}/start/{query}")
        self.assertEqual(response.status_code, 302)
        return parse_qs(urlparse(response["Location"]).query)

    def finish(self, provider="github", state=None, get=None, token_status=200):
        params = self.start(provider)
        state = state if state is not None else params["state"][0]
        token = FakeResponse({"access_token": "t0ken"} if token_status == 200 else {"error": "bad"}, token_status)
        with mock.patch("accounts.oauth.requests.post", return_value=token) as post, \
                mock.patch("accounts.oauth.requests.get", side_effect=get or fake_github()):
            response = self.client.get(f"/auth/oauth/{provider}/callback/", {"code": "abc", "state": state})
        return response, post, params

    def test_start_redirects_with_state(self):
        params = self.start()
        self.assertEqual(params["client_id"], ["gh-id"])
        self.assertEqual(params["redirect_uri"], ["http://localhost:4173/auth/oauth/github/callback/"])
        self.assertGreater(len(params["state"][0]), 30)

    def test_google_uses_pkce(self):
        params = self.start("google")
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertIn("code_challenge", params)

    def test_not_configured_shows_message(self):
        with override_settings(OAUTH_PROVIDERS={"github": {"client_id": ""}, "google": {"client_id": ""}}):
            response = self.client.get("/auth/oauth/github/start/")
        self.assertContains(response, "isn&#x27;t set up", status_code=400)

    def test_new_user_is_created_verified_with_no_password(self):
        response, post, _ = self.finish(get=fake_github(uid=7, email="new@example.com", name="New Person"))
        self.assertRedirects(response, "/app/index.html", fetch_redirect_response=False)
        user = User.objects.get(email="new@example.com")
        self.assertTrue(user.email_verified)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.name, "New Person")
        self.assertTrue(SocialAccount.objects.filter(user=user, provider="github", uid="7").exists())
        # The client secret goes server-to-server only.
        self.assertEqual(post.call_args.kwargs["data"]["client_secret"], "gh-secret")

    def test_existing_user_is_linked_by_verified_email(self):
        self.finish()
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(self.user.social_accounts.get().uid, "42")
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_unverified_provider_email_is_never_linked(self):
        response, _, _ = self.finish(get=fake_github(verified=False))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(SocialAccount.objects.exists())
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_second_login_uses_the_link_even_if_email_changed(self):
        self.finish()
        self.client.logout()
        self.finish(get=fake_github(email="renamed@example.com"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_wrong_state_is_rejected(self):
        response, post, _ = self.finish(state="forged")
        self.assertContains(response, "invalid_state", status_code=400)
        post.assert_not_called()

    def test_provider_error_and_cancel(self):
        self.start()
        response = self.client.get("/auth/oauth/github/callback/", {"error": "access_denied", "state": "x"})
        self.assertContains(response, "access_denied", status_code=400)
        response, _, _ = self.finish(token_status=400)
        self.assertEqual(response.status_code, 502)

    def test_connect_from_settings(self):
        other = User.objects.create_user(email="sam@example.com", password=None, name="Sam", email_verified=True)
        self.client.force_login(other)
        params = self.start(query="?connect=1")
        with mock.patch("accounts.oauth.requests.post", return_value=FakeResponse({"access_token": "t"})), \
                mock.patch("accounts.oauth.requests.get", side_effect=fake_github(uid=99, email="sam-gh@example.com")):
            response = self.client.get("/auth/oauth/github/callback/", {"code": "abc", "state": params["state"][0]})
        self.assertRedirects(response, "/app/settings.html#connected", fetch_redirect_response=False)
        self.assertEqual(other.social_accounts.get().uid, "99")

    def test_two_factor_still_required(self):
        self.user.totp_enabled = True
        self.user.totp_secret = "JBSWY3DPEHPK3PXP"
        self.user.save()
        response, _, _ = self.finish()
        self.assertTrue(response["Location"].startswith("/auth/login.html?mfa=1"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_apple_shows_not_available(self):
        self.assertContains(self.client.get("/auth/oauth/apple/start/"), "Apple", status_code=400)
