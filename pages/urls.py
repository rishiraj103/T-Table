from django.urls import path, re_path

from . import views

app_name = "pages"

urlpatterns = [
    path("", views.home, name="home"),
    path("index.html", views.home),
    # /auth/<name>.html and /app/<name>.html. The name is limited to letters,
    # digits and dashes so it can never escape the templates folder.
    re_path(r"^(?P<section>auth|app)/(?P<name>[a-z0-9-]+)\.html$", views.page, name="page"),
    re_path(r"^(?P<section>auth|app)/$", views.page, {"name": "index"}),
]
