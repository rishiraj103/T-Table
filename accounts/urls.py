from django.urls import path

from . import account_views, views

app_name = "accounts"

urlpatterns = [
    path("health/", views.health, name="health"),
    # Sign up and verify
    path("auth/signup/", views.SignupView.as_view(), name="signup"),
    path("auth/verify-email/", views.VerifyEmailView.as_view(), name="verify-email"),
    path("auth/verify-email/resend/", views.ResendVerificationView.as_view(), name="verify-email-resend"),
    # Log in and out
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/login/2fa/", views.LoginMfaView.as_view(), name="login-2fa"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("auth/magic-link/", views.MagicLinkRequestView.as_view(), name="magic-link"),
    path("auth/magic-link/login/", views.MagicLinkLoginView.as_view(), name="magic-link-login"),
    # Forgot / reset password
    path("auth/password/forgot/", views.ForgotPasswordView.as_view(), name="password-forgot"),
    path("auth/password/reset/check/", views.ResetPasswordCheckView.as_view(), name="password-reset-check"),
    path("auth/password/reset/", views.ResetPasswordView.as_view(), name="password-reset"),
    # The logged-in user
    path("auth/me/", views.MeView.as_view(), name="me"),
    path("auth/password/change/", account_views.ChangePasswordView.as_view(), name="password-change"),
    path("auth/email/change/", account_views.ChangeEmailView.as_view(), name="email-change"),
    path("auth/email/change/confirm/", account_views.ConfirmEmailChangeView.as_view(), name="email-change-confirm"),
    path("auth/sessions/", account_views.SessionListView.as_view(), name="sessions"),
    path("auth/sessions/logout-others/", account_views.LogoutOthersView.as_view(), name="sessions-logout-others"),
    path("auth/sessions/<int:pk>/", account_views.SessionRevokeView.as_view(), name="session-revoke"),
    path("auth/social/<str:provider>/", account_views.DisconnectProviderView.as_view(), name="social-disconnect"),
    path("auth/2fa/setup/", account_views.TwoFactorSetupView.as_view(), name="2fa-setup"),
    path("auth/2fa/enable/", account_views.TwoFactorEnableView.as_view(), name="2fa-enable"),
    path("auth/2fa/disable/", account_views.TwoFactorDisableView.as_view(), name="2fa-disable"),
    path("auth/account/delete/", account_views.DeleteAccountView.as_view(), name="account-delete"),
]
