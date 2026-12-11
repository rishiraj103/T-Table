from django.contrib import admin
from django.urls import include, path

from accounts import oauth

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("accounts.urls")),
    # Google / GitHub sign-in: browser redirects, so plain Django views.
    path("auth/oauth/<str:provider>/start/", oauth.start, name="oauth-start"),
    path("auth/oauth/<str:provider>/callback/", oauth.callback, name="oauth-callback"),
    # Site pages last, so the routes above are matched first.
    path("", include("pages.urls")),
]

# Used when DEBUG is off; with DEBUG on Django shows its own debug 404 page.
handler404 = "pages.views.not_found"
