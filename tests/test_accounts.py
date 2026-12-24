import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from tests.factories import DEFAULT_PASSWORD

User = get_user_model()


@pytest.mark.django_db
class TestUserModel:
    def test_create_user_uses_email(self):
        user = User.objects.create_user(email="A@Example.COM", password="x")
        assert user.email == "A@example.com"
        assert not user.is_staff
        assert user.check_password("x")

    def test_create_user_requires_email(self):
        with pytest.raises(ValueError):
            User.objects.create_user(email="", password="x")

    def test_create_superuser(self):
        admin = User.objects.create_superuser(email="admin@example.com", password="x")
        assert admin.is_staff and admin.is_superuser


@pytest.mark.django_db
class TestWebAuth:
    def test_signup_creates_user_and_logs_in(self, client):
        response = client.post(
            reverse("accounts:signup"),
            {
                "email": "new@example.com",
                "password1": DEFAULT_PASSWORD,
                "password2": DEFAULT_PASSWORD,
            },
        )
        assert response.status_code == 302
        assert User.objects.filter(email="new@example.com").exists()
        assert client.get(reverse("core:home")).context["user"].is_authenticated

    def test_signup_rejects_duplicate_email(self, client, user):
        response = client.post(
            reverse("accounts:signup"),
            {"email": user.email, "password1": DEFAULT_PASSWORD, "password2": DEFAULT_PASSWORD},
        )
        assert response.status_code == 200
        assert User.objects.filter(email=user.email).count() == 1

    def test_login_and_logout(self, client, user):
        response = client.post(
            reverse("accounts:login"), {"username": user.email, "password": DEFAULT_PASSWORD}
        )
        assert response.status_code == 302
        assert client.get(reverse("core:home")).context["user"] == user

        client.post(reverse("accounts:logout"))
        assert not client.get(reverse("core:home")).context["user"].is_authenticated

    def test_login_wrong_password(self, client, user):
        response = client.post(
            reverse("accounts:login"), {"username": user.email, "password": "wrong"}
        )
        assert response.status_code == 200
        assert not response.context["user"].is_authenticated


@pytest.mark.django_db
class TestApiAuth:
    def test_api_requires_authentication(self, api_client):
        assert api_client.get(reverse("api:root")).status_code in (401, 403)

    def test_obtain_token_and_use_it(self, api_client, user):
        response = api_client.post(
            reverse("api:token"), {"email": user.email, "password": DEFAULT_PASSWORD}
        )
        assert response.status_code == 200
        token = response.json()["token"]

        api_client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        assert api_client.get(reverse("api:root")).status_code == 200

    def test_obtain_token_bad_credentials(self, api_client, user):
        response = api_client.post(reverse("api:token"), {"email": user.email, "password": "no"})
        assert response.status_code == 400
