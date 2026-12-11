from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("health/", views.health, name="health"),
    path("auth/signup/", views.SignupView.as_view(), name="signup"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
]
