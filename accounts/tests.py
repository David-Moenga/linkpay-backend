from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

User = get_user_model()


class AuthTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def register_user(self, username="alice", email="alice@test.com", password="Strong!pass123", account_type="individual"):
        return self.client.post(
            "/api/auth/register/",
            {
                "username": username,
                "email": email,
                "password": password,
                "account_type": account_type,
            },
            format="json",
        )

    def test_register_and_login(self):
        r = self.register_user()
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertIn("access", r.data)
        self.assertEqual(User.objects.count(), 1)

        r2 = self.client.post("/api/auth/login/", {"email": "alice@test.com", "password": "Strong!pass123"}, format="json")
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertIn("access", r2.data)

    def test_register_returns_tokens_and_user_payload(self):
        r = self.register_user()
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertIn("access", r.data)
        self.assertIn("refresh", r.data)
        self.assertEqual(r.data["user"]["email"], "alice@test.com")
        self.assertEqual(r.data["user"]["username"], "alice")
        self.assertEqual(r.data["user"]["account_type"], "individual")

    def test_register_rejects_duplicate_email(self):
        self.assertEqual(self.register_user().status_code, status.HTTP_201_CREATED)

        r = self.client.post(
            "/api/auth/register/",
            {"username": "alice2", "email": "alice@test.com", "password": "Strong!pass123"},
            format="json",
        )
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", r.data)

    def test_register_rejects_duplicate_username(self):
        self.assertEqual(self.register_user(username="alice", email="alice@test.com").status_code, status.HTTP_201_CREATED)

        r = self.client.post(
            "/api/auth/register/",
            {"username": "alice", "email": "alice2@test.com", "password": "Strong!pass123"},
            format="json",
        )
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("username", r.data)

    def test_register_rejects_weak_password(self):
        r = self.client.post(
            "/api/auth/register/",
            {"username": "alice", "email": "alice@test.com", "password": "1234", "account_type": "individual"},
            format="json",
        )
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", r.data)
        self.assertEqual(User.objects.count(), 0)

    def test_login_rejects_unknown_email(self):
        r = self.client.post("/api/auth/login/", {"email": "ghost@test.com", "password": "Strong!pass123"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_rejects_wrong_password(self):
        self.register_user()
        r = self.client.post("/api/auth/login/", {"email": "alice@test.com", "password": "Wrong!pass123"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_rejects_inactive_user(self):
        user = User.objects.create_user(username="alice", email="alice@test.com", password="Strong!pass123")
        user.is_active = False
        user.save()
        r = self.client.post("/api/auth/login/", {"email": "alice@test.com", "password": "Strong!pass123"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_returns_current_user(self):
        token = str(AccessToken.for_user(User.objects.create_user(username="alice", email="alice@test.com", password="Strong!pass123")))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "alice@test.com")

    def test_me_requires_authentication(self):
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_blacklists_refresh_token(self):
        self.register_user()
        login_response = self.client.post("/api/auth/login/", {"email": "alice@test.com", "password": "Strong!pass123"}, format="json")
        self.assertEqual(login_response.status_code, status.HTTP_200_OK)
        refresh = login_response.data["refresh"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_response.data['access']}")
        logout_response = self.client.post("/api/auth/logout/", {"refresh": refresh}, format="json")
        self.assertEqual(logout_response.status_code, status.HTTP_204_NO_CONTENT)

        refresh_response = self.client.post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(refresh_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_rotates_tokens(self):
        self.register_user()
        login_response = self.client.post("/api/auth/login/", {"email": "alice@test.com", "password": "Strong!pass123"}, format="json")
        self.assertEqual(login_response.status_code, status.HTTP_200_OK)
        refresh = login_response.data["refresh"]

        refresh_response = self.client.post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(refresh_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", refresh_response.data)
        self.assertIn("refresh", refresh_response.data)

        old_access_response = self.client.post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(old_access_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_lookup_requires_auth(self):
        r = self.client.get("/api/users/lookup/?q=alice")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)
