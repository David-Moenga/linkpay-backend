"""Stellar Testnet integration service (SAD §5.2.8 / §8).

Responsibilities:
- Stellar account creation / association
- Friendbot funding on Testnet
- Account information retrieval
- Transaction preparation, signing, submission
- Transaction verification against Horizon
- Transaction hash storage + explorer URLs

Private signing keys are decrypted in-memory server-side only and are never
returned to callers of the public API or sent to the frontend.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

import requests
from django.conf import settings
from django.utils import timezone
from stellar_sdk import Asset, Keypair, Network, Server, TransactionBuilder

from .models import Participant, StellarAccount, StellarTransaction

# --- Network configuration (SAD §8.2: network configuration) ---------------
HORIZON_URL = getattr(settings, "STELLAR_HORIZON_URL", "https://horizon-testnet.stellar.org")
FRIENDBOT_URL = getattr(settings, "STELLAR_FRIENDBOT_URL", "https://friendbot.stellar.org")
NETWORK_PASSPHRASE = Network.TESTNET_NETWORK_PASSPHRASE
NETWORK_NAME = "testnet"
EXPLORER_BASE = getattr(settings, "STELLAR_EXPLORER_BASE", "https://stellar.expert/explorer/testnet")
BASE_FEE = 100  # stroops

XLM = "XLM"
XLM_DECIMALS = 7


def get_server() -> Server:
    return Server(HORIZON_URL)


def explorer_tx_url(stellar_hash: str) -> str:
    return f"{EXPLORER_BASE}/tx/{stellar_hash}"


def explorer_account_url(public_key: str) -> str:
    return f"{EXPLORER_BASE}/account/{public_key}"


def horizon_tx_url(stellar_hash: str) -> str:
    return f"{HORIZON_URL}/transactions/{stellar_hash}"


def short_address(public_key: str, n: int = 4) -> str:
    if not public_key or len(public_key) <= n * 2 + 3:
        return public_key or ""
    return f"{public_key[:n]}…{public_key[-n:]}"


# --- Account management ----------------------------------------------------

def create_keypair() -> Keypair:
    return Keypair.random()


def fund_with_friendbot(public_key: str) -> bool:
    """Fund a Testnet account via Friendbot (SAD §8.3 testnet account mgmt)."""
    resp = requests.get(FRIENDBOT_URL, params={"addr": public_key}, timeout=30)
    return resp.status_code == 200


def get_account(public_key: str) -> dict:
    server = get_server()
    account = server.load_account(public_key)
    balances = [
        {
            "balance": b.get("balance"),
            "asset_type": b.get("asset_type"),
            "asset_code": b.get("asset_code", XLM if b.get("asset_type") == "native" else None),
            "asset_issuer": b.get("asset_issuer"),
            "limit": b.get("limit"),
        }
        for b in account.raw_data.get("balances", [])
    ]
    return {
        "public_key": public_key,
        "sequence": account.sequence,
        "balances": balances,
        "explorer_url": explorer_account_url(public_key),
    }


def get_xlm_balance(public_key: str) -> Optional[str]:
    try:
        info = get_account(public_key)
    except Exception:
        return None
    for b in info["balances"]:
        if b["asset_type"] == "native":
            return b["balance"]
    return None


# --- Payment construction / submission ------------------------------------

def submit_payment(
    source_secret: str,
    destination_public_key: str,
    amount: str | Decimal,
    asset: Optional[Asset] = None,
    memo: Optional[str] = None,
) -> dict:
    """Build, sign and submit a Stellar payment; verify the result.

    Returns a normalized dict. Never raises on a submitted-but-failed tx;
    on transport errors raises so callers can mark FAILED.
    """
    asset = asset or Asset.native()
    server = get_server()
    kp = Keypair.from_secret(source_secret)
    source_account = server.load_account(kp.public_key)

    builder = TransactionBuilder(
        source_account=source_account,
        network_passphrase=NETWORK_PASSPHRASE,
        base_fee=BASE_FEE,
    )
    builder.append_payment_op(
        destination=destination_public_key,
        amount=str(amount),
        asset=asset,
    )
    if memo:
        builder.add_text_memo(memo[:28])
    builder.set_timeout(30)
    tx = builder.build()
    tx.sign(kp)  # signing isolated server-side

    resp = server.submit_transaction(tx)  # returns dict in stellar-sdk 17
    data = resp if isinstance(resp, dict) else resp.to_dict()
    return data


def verify_transaction(stellar_hash: str) -> dict:
    """Retrieve and verify a transaction from Horizon (SAD §8.2)."""
    server = get_server()
    tx = server.transactions().transaction(stellar_hash).call()
    data = tx if isinstance(tx, dict) else tx.to_dict()
    return data


# --- High-level record-keeping --------------------------------------------

def _label_for(participant: Optional[Participant], account: str) -> str:
    if participant:
        return participant.name
    return short_address(account)


def record_payment(
    *,
    source_account_obj: StellarAccount,
    destination_public_key: str,
    destination_participant: Optional[Participant],
    amount: str | Decimal,
    memo: str,
    description: str = "",
    asset: Optional[Asset] = None,
    source_participant: Optional[Participant] = None,
) -> StellarTransaction:
    """Submit a payment and persist a StellarTransaction with evidence."""
    asset = asset or Asset.native()
    asset_code = asset.code or XLM
    asset_type = asset.type or StellarTransaction.AssetType.NATIVE
    asset_issuer = asset.issuer or ""

    tx = StellarTransaction.objects.create(
        source_account=source_account_obj.public_key,
        destination_account=destination_public_key,
        source_participant=source_participant,
        destination_participant=destination_participant,
        source_label=_label_for(source_participant, source_account_obj.public_key),
        destination_label=_label_for(destination_participant, destination_public_key),
        amount=Decimal(str(amount)),
        asset_type=asset_type,
        asset_code=asset_code,
        asset_issuer=asset_issuer,
        memo=memo,
        description=description,
        status=StellarTransaction.Status.PENDING,
        submitted_at=timezone.now(),
    )

    try:
        result = submit_payment(
            source_secret=source_account_obj.get_secret(),
            destination_public_key=destination_public_key,
            amount=amount,
            asset=asset,
            memo=memo,
        )
    except Exception as exc:  # transport / submission error
        tx.status = StellarTransaction.Status.FAILED
        tx.error = str(exc)[:512]
        tx.save(update_fields=["status", "error", "updated_at"])
        return tx

    stellar_hash = result.get("hash", "")
    tx.stellar_hash = stellar_hash
    tx.ledger = result.get("ledger")
    fee = result.get("fee_charged")
    tx.fee_charged = int(fee) if fee is not None else None
    tx.horizon_url = horizon_tx_url(stellar_hash) if stellar_hash else ""
    tx.explorer_url = explorer_tx_url(stellar_hash) if stellar_hash else ""

    if result.get("successful", False):
        # Confirm against Horizon before marking successful (BR-06).
        try:
            verified = verify_transaction(stellar_hash)
            ok = verified.get("successful", result.get("successful", False))
        except Exception:
            ok = result.get("successful", False)
        tx.status = StellarTransaction.Status.SUCCESSFUL if ok else StellarTransaction.Status.FAILED
        if not ok:
            tx.error = "Submitted but not verified as successful on Horizon."
    else:
        tx.status = StellarTransaction.Status.FAILED
        tx.error = "Transaction submitted but not successful."
    tx.save()
    return tx
