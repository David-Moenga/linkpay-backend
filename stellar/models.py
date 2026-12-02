import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models

from .encryption import decrypt_secret, encrypt_secret


class Participant(models.Model):
    """A LinkPay participant in the Stellar demo ecosystem.

    Simple profile: name, role, contact, LinkPay ID and an associated
    Stellar testnet account. Mirrors SRS FR-03 / FR-04 and the
    "participant's profile" deliverable.
    """

    class Role(models.TextChoices):
        INDIVIDUAL = "individual", "Individual / Customer"
        MERCHANT = "merchant", "Merchant / Small business"
        FREELANCER = "freelancer", "Freelancer / Service provider"
        SUPPLIER = "supplier", "Supplier / Business network"
        SERVICE_PROVIDER = "service_provider", "Service provider"
        ADMIN = "admin", "Administrator"

    name = models.CharField(max_length=255)
    role = models.CharField(max_length=32, choices=Role.choices, default=Role.INDIVIDUAL)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    linkpay_id = models.CharField(max_length=32, unique=True, editable=False)
    is_team_test_account = models.BooleanField(
        default=True, help_text="Testnet account created for LinkPay team demonstration."
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="participant",
    )
    stellar_account = models.OneToOneField(
        "StellarAccount",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="participant",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.linkpay_id:
            self.linkpay_id = "LP-" + uuid.uuid4().hex[:10].upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class StellarAccount(models.Model):
    """A Stellar account. Secret seed is encrypted at rest, server-side only."""

    public_key = models.CharField(max_length=128, unique=True)
    encrypted_secret = models.TextField(blank=True, editable=False)
    label = models.CharField(max_length=255, blank=True)
    is_testnet = models.BooleanField(default=True)
    funded = models.BooleanField(default=False)
    funded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def set_secret(self, secret_seed: str) -> None:
        self.encrypted_secret = encrypt_secret(secret_seed)

    def get_secret(self) -> str:
        """Server-side only. Never expose this value through the API."""
        return decrypt_secret(self.encrypted_secret)

    def __str__(self):
        return self.public_key


class StellarTransaction(models.Model):
    """A blockchain transaction reference (SRS FR-16, SAD §8.5).

    Kept distinct from internal LinkPay ledger transactions: this records
    what happened on the Stellar network plus its explorer evidence.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCESSFUL = "successful", "Successful"
        FAILED = "failed", "Failed"

    class AssetType(models.TextChoices):
        NATIVE = "native", "Native"
        CREDIT_ALPHANUM4 = "credit_alphanum4", "Credit (4-char)"
        CREDIT_ALPHANUM12 = "credit_alphanum12", "Credit (12-char)"

    internal_reference = models.CharField(max_length=40, unique=True, editable=False)
    stellar_hash = models.CharField(max_length=128, blank=True, db_index=True)

    source_account = models.CharField(max_length=128)
    destination_account = models.CharField(max_length=128)
    source_participant = models.ForeignKey(
        Participant, null=True, blank=True, on_delete=models.SET_NULL, related_name="stellar_sent"
    )
    destination_participant = models.ForeignKey(
        Participant, null=True, blank=True, on_delete=models.SET_NULL, related_name="stellar_received"
    )
    source_label = models.CharField(max_length=255, blank=True)
    destination_label = models.CharField(max_length=255, blank=True)

    amount = models.DecimalField(max_digits=30, decimal_places=7, default=Decimal("0"))
    asset_type = models.CharField(max_length=24, choices=AssetType.choices, default=AssetType.NATIVE)
    asset_code = models.CharField(max_length=16, default="XLM")
    asset_issuer = models.CharField(max_length=128, blank=True)

    memo = models.CharField(max_length=64, blank=True)
    description = models.CharField(max_length=255, blank=True)

    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    ledger = models.BigIntegerField(null=True, blank=True)
    fee_charged = models.BigIntegerField(null=True, blank=True)
    error = models.CharField(max_length=512, blank=True)

    explorer_url = models.URLField(max_length=512, blank=True)
    horizon_url = models.URLField(max_length=512, blank=True)

    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.internal_reference:
            self.internal_reference = "STX-" + uuid.uuid4().hex[:12].upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.stellar_hash or self.internal_reference
