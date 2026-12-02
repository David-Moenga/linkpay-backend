from rest_framework import serializers

from .models import Participant, StellarAccount, StellarTransaction
from .service import explorer_account_url, get_xlm_balance, short_address


class StellarAccountSerializer(serializers.ModelSerializer):
    """Public-safe view. The encrypted secret is NEVER exposed."""

    explorer_url = serializers.SerializerMethodField()
    display_address = serializers.SerializerMethodField()

    class Meta:
        model = StellarAccount
        fields = (
            "public_key",
            "display_address",
            "label",
            "is_testnet",
            "funded",
            "funded_at",
            "created_at",
            "explorer_url",
        )
        read_only_fields = fields

    def get_explorer_url(self, obj):
        return explorer_account_url(obj.public_key)

    def get_display_address(self, obj):
        return short_address(obj.public_key, 6)


class ParticipantSerializer(serializers.ModelSerializer):
    stellar_account = StellarAccountSerializer(read_only=True)
    stellar_public_key = serializers.SerializerMethodField()
    transaction_count = serializers.SerializerMethodField()

    class Meta:
        model = Participant
        fields = (
            "id",
            "name",
            "role",
            "email",
            "phone",
            "linkpay_id",
            "is_team_test_account",
            "stellar_account",
            "stellar_public_key",
            "transaction_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_stellar_public_key(self, obj):
        return obj.stellar_account.public_key if obj.stellar_account else None

    def get_transaction_count(self, obj):
        return StellarTransaction.objects.filter(
            source_participant=obj
        ).count() + StellarTransaction.objects.filter(destination_participant=obj).count()


class ParticipantDetailSerializer(ParticipantSerializer):
    on_chain_balance_xlm = serializers.SerializerMethodField()

    class Meta(ParticipantSerializer.Meta):
        fields = ParticipantSerializer.Meta.fields + ("on_chain_balance_xlm",)

    def get_on_chain_balance_xlm(self, obj):
        if not obj.stellar_account:
            return None
        return get_xlm_balance(obj.stellar_account.public_key)


class StellarTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = StellarTransaction
        fields = (
            "id",
            "internal_reference",
            "stellar_hash",
            "source_account",
            "destination_account",
            "source_participant",
            "destination_participant",
            "source_label",
            "destination_label",
            "amount",
            "asset_type",
            "asset_code",
            "asset_issuer",
            "memo",
            "description",
            "status",
            "ledger",
            "fee_charged",
            "error",
            "explorer_url",
            "horizon_url",
            "submitted_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields
