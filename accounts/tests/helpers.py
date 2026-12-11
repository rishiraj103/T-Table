import re

from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User

PASSWORD = "sunrise-walk-42"


class AuthTestCase(TestCase):
    """Common setup: a fresh API client, empty throttle counters, one user."""

    def setUp(self):
        cache.clear()  # throttle counters live in the cache
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="alex@example.com", password=PASSWORD, name="Alex Rivera", email_verified=True
        )

    def post(self, url, data=None):
        return self.client.post(url, data or {}, format="json")

    def last_email(self):
        return mail.outbox[-1]

    def code_from_last_email(self):
        return re.search(r"\b(\d{6})\b", self.last_email().body).group(1)

    def link_from_last_email(self):
        return re.search(r"(http\S+)", self.last_email().body).group(1)
