"""Seed a Merchant Payment demonstration (SRS §9.4 Merchant Payment Workflow,
FR-10 Payment Requests, FR-14 Merchant Management, FR-11 QR Payments).

Creates a merchant + a customer + a pending KES payment request so you can
demonstrate: merchant creates request -> customer pays -> merchant confirmation
-> receipt. Test environment; simulated funds; no real money.
"""

from decimal import Decimal

from django.core.management.base import BaseCommand

from accounts.models import User
from requests_app.models import PaymentRequest

MERCHANT_USERNAME = "greenbasket"
MERCHANT_EMAIL = "merchant@linkpay.test"
MERCHANT_PASSWORD = "MerchantPass123!"
CUSTOMER_USERNAME = "alice"
CUSTOMER_EMAIL = "alice@test.com"
CUSTOMER_PASSWORD = "Strong!pass123"


class Command(BaseCommand):
    help = "Seed a merchant + customer + pending payment request for a merchant-payment demo."

    def handle(self, *args, **options):
        merchant, _ = User.objects.get_or_create(
            username=MERCHANT_USERNAME,
            defaults={"email": MERCHANT_EMAIL, "account_type": User.AccountType.MERCHANT, "business_name": "Green Basket Shop"},
        )
        merchant.email = MERCHANT_EMAIL
        merchant.account_type = User.AccountType.MERCHANT
        merchant.business_name = "Green Basket Shop"
        merchant.is_verified = True
        merchant.set_password(MERCHANT_PASSWORD)
        merchant.save()

        customer, _ = User.objects.get_or_create(
            username=CUSTOMER_USERNAME,
            defaults={"email": CUSTOMER_EMAIL, "account_type": User.AccountType.INDIVIDUAL},
        )
        customer.email = CUSTOMER_EMAIL
        customer.account_type = User.AccountType.INDIVIDUAL
        customer.set_password(CUSTOMER_PASSWORD)
        customer.save()

        pr, created = PaymentRequest.objects.get_or_create(
            reference="PR-DEMO00001",
            defaults={
                "merchant": merchant,
                "amount": Decimal("1500.00"),
                "currency": "KES",
                "description": "Green Basket Shop — groceries",
                "status": PaymentRequest.Status.PENDING,
            },
        )
        if not created:
            pr.merchant = merchant
            pr.amount = Decimal("1500.00")
            pr.currency = "KES"
            pr.description = "Green Basket Shop — groceries"
            pr.status = PaymentRequest.Status.PENDING
            pr.paid_transaction = None
            pr.customer = None
            pr.save()

        self.stdout.write(self.style.SUCCESS("Merchant payment demo seeded."))
        self.stdout.write(f"  Merchant: {merchant.username} ({merchant.business_name})  login {MERCHANT_EMAIL} / {MERCHANT_PASSWORD}")
        self.stdout.write(f"  Customer: {customer.username}  login {CUSTOMER_EMAIL} / {CUSTOMER_PASSWORD}")
        self.stdout.write(f"  Payment request: {pr.reference}  KES {pr.amount}  status={pr.status}")
        self.stdout.write("  Pay as customer: POST /api/payment-requests/PR-DEMO00001/pay/ (Bearer customer token)")
