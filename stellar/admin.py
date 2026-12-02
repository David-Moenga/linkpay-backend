from django.contrib import admin

from .models import Participant, StellarAccount, StellarTransaction


@admin.register(StellarAccount)
class StellarAccountAdmin(admin.ModelAdmin):
    list_display = ("public_key", "label", "is_testnet", "funded", "created_at")
    readonly_fields = ("public_key", "encrypted_secret", "funded_at", "created_at")
    search_fields = ("public_key", "label")

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = ("name", "role", "linkpay_id", "is_team_test_account", "created_at")
    search_fields = ("name", "email", "linkpay_id")


@admin.register(StellarTransaction)
class StellarTransactionAdmin(admin.ModelAdmin):
    list_display = ("internal_reference", "stellar_hash", "amount", "asset_code", "status", "created_at")
    search_fields = ("stellar_hash", "internal_reference", "source_account", "destination_account")
    readonly_fields = [f.name for f in StellarTransaction._meta.fields]
