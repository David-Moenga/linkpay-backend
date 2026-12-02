from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from wallets.models import Wallet
from transactions.models import Transaction
from .models import PaymentRequest, Report

User = get_user_model()


class PaymentRequestTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.merchant = User.objects.create_user(username="bob", email="bob@test.com", password="Strong!pass123", account_type="merchant")
        self.customer = User.objects.create_user(username="alice", email="alice@test.com", password="Strong!pass123", account_type="individual")
        Wallet.objects.filter(user=self.customer).update(balance=Decimal("500.00"))
        Wallet.objects.filter(user=self.merchant).update(balance=Decimal("0.00"))
        self.customer_token = str(AccessToken.for_user(self.customer))
        self.merchant_token = str(AccessToken.for_user(self.merchant))

    def authorize(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return self.client

    def create_payment_request(self, customer_username="alice", amount="50.00", description="Invoice", expires_at=None):
        payload = {"amount": amount, "description": description, "customer_username": customer_username}
        if expires_at is not None:
            payload["expires_at"] = expires_at
        return self.client.post("/api/payment-requests/", payload, format="json")

    def test_create_and_pay_request(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        r = self.client.post("/api/payment-requests/", {"amount": "50.00", "description": "Invoice", "customer_username": "alice"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        ref = r.data["reference"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.customer_token}")
        r2 = self.client.post(f"/api/payment-requests/{ref}/pay/", {}, format="json")
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertEqual(r2.data["payment_request"]["status"], "paid")
        self.customer.refresh_from_db()
        self.merchant.refresh_from_db()
        self.assertEqual(self.customer.wallet.balance, Decimal("450.00"))
        self.assertEqual(self.merchant.wallet.balance, Decimal("50.00"))

    def test_create_payment_request_requires_auth(self):
        r = self.client.post("/api/payment-requests/", {"amount": "50.00", "description": "Invoice", "customer_username": "alice"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_payment_request_for_unknown_customer(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        r = self.create_payment_request(customer_username="ghost")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("customer_username", r.data)
        self.assertEqual(PaymentRequest.objects.count(), 0)

    def test_create_payment_request_without_customer(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        r = self.create_payment_request(customer_username="")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(r.data["customer_username"])

    def test_pay_request_not_found(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.customer_token}")
        r = self.client.post("/api/payment-requests/NOPE123/pay/", {}, format="json")
        self.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND)

    def test_merchant_cannot_pay_own_request(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        create_response = self.create_payment_request(customer_username="alice")
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        ref = create_response.data["reference"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        r = self.client.post(f"/api/payment-requests/{ref}/pay/", {}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(PaymentRequest.objects.get(reference=ref).status, PaymentRequest.Status.PENDING)

    def test_pay_request_for_another_customer_forbidden(self):
        stranger = User.objects.create_user(username="carol", email="carol@test.com", password="Strong!pass123")
        stranger_token = str(AccessToken.for_user(stranger))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        create_response = self.create_payment_request(customer_username="alice")
        ref = create_response.data["reference"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {stranger_token}")
        r = self.client.post(f"/api/payment-requests/{ref}/pay/", {}, format="json")
        self.assertEqual(r.status_code, status.HTTP_403_FORBIDDEN)

    def test_pay_request_insufficient_balance_returns_400(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        create_response = self.create_payment_request(customer_username="alice", amount="50.00")
        ref = create_response.data["reference"]

        Wallet.objects.filter(user=self.customer).update(balance=Decimal("10.00"))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.customer_token}")
        r = self.client.post(f"/api/payment-requests/{ref}/pay/", {}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(PaymentRequest.objects.get(reference=ref).status, PaymentRequest.Status.PENDING)

    def test_pay_request_marks_expired(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        create_response = self.create_payment_request(customer_username="alice", amount="50.00", expires_at="2000-01-01T00:00:00Z")
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        ref = create_response.data["reference"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.customer_token}")
        r = self.client.post(f"/api/payment-requests/{ref}/pay/", {}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(PaymentRequest.objects.get(reference=ref).status, PaymentRequest.Status.EXPIRED)

    def test_report_is_created(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.merchant_token}")
        create_response = self.create_payment_request(customer_username="alice", amount="50.00")
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        ref = create_response.data["reference"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.customer_token}")
        pay_response = self.client.post(f"/api/payment-requests/{ref}/pay/", {}, format="json")
        self.assertEqual(pay_response.status_code, status.HTTP_200_OK)
        transaction = Transaction.objects.get(payment_request=create_response.data["id"])

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.customer_token}")
        report_response = self.client.post(
            "/api/reports/", {"transaction": transaction.id, "reason": "Fraudulent activity"}, format="json"
        )
        self.assertEqual(report_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Report.objects.count(), 1)
        self.assertEqual(Report.objects.first().reporter, self.customer)
