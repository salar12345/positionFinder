from django.contrib.auth import views as auth_views
from django.urls import path

from apps.core.ratelimit import rate_limit

from . import views

app_name = "accounts"
urlpatterns = [
    path(
        "signup/",
        rate_limit("signup", 5, 3600, by="ip")(views.SignupView.as_view()),
        name="signup",
    ),
    path(
        "login/",
        rate_limit("login", 10, 60, by="ip")(
            auth_views.LoginView.as_view(
                template_name="accounts/login.html", redirect_authenticated_user=True
            )
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
]
