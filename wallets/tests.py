from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from .models import Wallet

User = get_user_model()


class WalletTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="alice", email="alice@test.com", password="Strong!pass123", account_type="individual"
        )
        self.merchant = User.objects.create_user(
            username="bob", email="bob@test.com", password="Strong!pass123", account_type="merchant"
        )
        Wallet.objects.filter(user=self.user).update(balance=Decimal("500.00"))
        Wallet.objects.filter(user=self.merchant).update(balance=Decimal("0.00"))

    def authenticate(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
        return self.client

    def test_wallet_is_created_for_new_user(self):
        self.assertTrue(Wallet.objects.filter(user=self.user).exists())
        self.assertEqual(Wallet.objects.get(user=self.user).currency, "KES")

    def test_wallet_overview_requires_authentication(self):
        response = self.client.get("/api/wallet/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_wallet_overview_rejects_invalid_token(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
        response = self.client.get("/api/wallet/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_wallet_overview_returns_wallet_for_authenticated_user(self):
        self.authenticate(self.user)
        response = self.client.get("/api/wallet/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["public_id"], Wallet.objects.get(user=self.user).public_id)
        self.assertEqual(response.data["currency"], "KES")
        self.assertEqual(Decimal(str(response.data["balance"])), Decimal("500.00"))
        self.assertTrue(response.data["is_testnet"])
        self.assertEqual(response.data["username"], "alice")
        self.assertEqual(response.data["display_name"], "alice")
        self.assertEqual(response.data["account_type"], "individual")

    def test_wallet_overview_does_not_expose_other_users_wallets(self):
        self.authenticate(self.merchant)
        response = self.client.get("/api/wallet/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "bob")
        self.assertEqual(Decimal(str(response.data["balance"])), Decimal("0.00"))
