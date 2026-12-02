from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from wallets.models import Wallet
from .models import Transaction

User = get_user_model()

PER_TRANSACTION_LIMIT = Decimal("100000.00")
DAILY_LIMIT = Decimal("500000.00")


class TransferTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.alice = User.objects.create_user(username="alice", email="alice@test.com", password="Strong!pass123", account_type="individual")
        self.bob = User.objects.create_user(username="bob", email="bob@test.com", password="Strong!pass123", account_type="merchant")
        # reset wallet balances deterministically
        Wallet.objects.filter(user=self.alice).update(balance=Decimal("1000.00"))
        Wallet.objects.filter(user=self.bob).update(balance=Decimal("0.00"))
        from rest_framework_simplejwt.tokens import AccessToken
        self.alice_token = str(AccessToken.for_user(self.alice))
        self.bob_token = str(AccessToken.for_user(self.bob))

    def authorize(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return self.client

    def test_transfer_updates_balances(self):
        self.authorize(self.alice_token)
        r = self.client.post("/api/transfers/", {"recipient_username": "bob", "amount": "100.00", "description": "test"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["status"], "completed")
        self.alice.refresh_from_db()
        self.bob.refresh_from_db()
        self.assertEqual(self.alice.wallet.balance, Decimal("900.00"))
        self.assertEqual(self.bob.wallet.balance, Decimal("100.00"))
        self.assertEqual(Transaction.objects.count(), 1)

    def test_transfer_requires_auth(self):
        r = self.client.post("/api/transfers/", {"recipient_username": "bob", "amount": "10.00"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_transfer_to_self_is_rejected(self):
        self.authorize(self.alice_token)
        r = self.client.post("/api/transfers/", {"recipient_username": "alice", "amount": "10.00"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_transfer_to_unknown_recipient_is_rejected(self):
        self.authorize(self.alice_token)
        r = self.client.post("/api/transfers/", {"recipient_username": "ghost", "amount": "10.00"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_transfer_amount_below_minimum_is_rejected(self):
        self.authorize(self.alice_token)
        r = self.client.post("/api/transfers/", {"recipient_username": "bob", "amount": "0.00"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_transfer_amount_above_limit_is_rejected(self):
        self.authorize(self.alice_token)
        r = self.client.post("/api/transfers/", {"recipient_username": "bob", "amount": "100000.01"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_transfer_insufficient_balance_returns_400(self):
        self.authorize(self.alice_token)
        Wallet.objects.filter(user=self.alice).update(balance=Decimal("10.00"))

        r = self.client.post("/api/transfers/", {"recipient_username": "bob", "amount": "50.00"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Transaction.objects.count(), 0)
        self.alice.refresh_from_db()
        self.bob.refresh_from_db()
        self.assertEqual(self.alice.wallet.balance, Decimal("10.00"))
        self.assertEqual(self.bob.wallet.balance, Decimal("0.00"))

    def test_transfer_daily_limit_exceeded_returns_400(self):
        Wallet.objects.filter(user=self.alice).update(balance=Decimal("1000000.00"))
        # Simulate six completed transfers today, totalling the daily limit.
        for _ in range(5):
            Transaction.objects.create(
                sender=self.alice,
                recipient=self.bob,
                amount=Decimal("100000.00"),
                status=Transaction.Status.COMPLETED,
                transaction_type=Transaction.Type.TRANSFER,
            )

        self.authorize(self.alice_token)
        r = self.client.post("/api/transfers/", {"recipient_username": "bob", "amount": "100000.00"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Transaction.objects.count(), 5)

    def test_transaction_list_only_returns_own_transactions(self):
        self.authorize(self.alice_token)
        self.client.post("/api/transfers/", {"recipient_username": "bob", "amount": "100.00", "description": "test"}, format="json")

        self.authorize(self.bob_token)
        list_response = self.client.get("/api/transactions/")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data), 1)

        stranger = User.objects.create_user(username="carol", email="carol@test.com", password="Strong!pass123")
        stranger_token = str(AccessToken.for_user(stranger))
        self.authorize(stranger_token)
        empty_response = self.client.get("/api/transactions/")
        self.assertEqual(empty_response.status_code, status.HTTP_200_OK)
        self.assertEqual(empty_response.data, [])

    def test_transaction_detail_returns_own_transaction(self):
        self.authorize(self.alice_token)
        create_response = self.client.post("/api/transfers/", {"recipient_username": "bob", "amount": "100.00", "description": "test"}, format="json")
        reference = create_response.data["reference"]

        detail_response = self.client.get(f"/api/transactions/{reference}/")
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.data["reference"], reference)

        stranger_token = str(AccessToken.for_user(User.objects.create_user(username="carol", email="carol2@test.com", password="Strong!pass123")))
        self.authorize(stranger_token)
        other_response = self.client.get(f"/api/transactions/{reference}/")
        self.assertEqual(other_response.status_code, status.HTTP_404_NOT_FOUND)
