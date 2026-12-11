from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("accounts.urls")),
    # Site pages last, so /admin/ and /api/ are matched first.
    path("", include("pages.urls")),
]

# Used when DEBUG is off; with DEBUG on Django shows its own debug 404 page.
handler404 = "pages.views.not_found"
