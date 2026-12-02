"""Create LinkPay team test accounts on Stellar Testnet and run real payments.

Deliverable: at least 3 successful testnet transactions across the team's
test accounts, each with a transaction hash / explorer evidence.

Usage:
    python manage.py seed_stellar_demo
    python manage.py seed_stellar_demo --names "Alice,Brian,Carol"
    python manage.py seed_stellar_demo --reset

Output evidence (JSON + Markdown) is written to backend/docs/ and a
public copy to linkpay-frontend/public/stellar-demo.json when present.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from stellar.models import Participant, StellarAccount, StellarTransaction
from stellar.serializers import ParticipantSerializer, StellarTransactionSerializer
from stellar.service import (
    EXPLORER_BASE,
    HORIZON_URL,
    NETWORK_NAME,
    create_keypair,
    fund_with_friendbot,
    get_xlm_balance,
    record_payment,
)

# Kenyan-context team test participants (names configurable via --names).
DEFAULT_TEAM = [
    ("Amina Kamau", Participant.Role.INDIVIDUAL),
    ("Brian Otieno", Participant.Role.MERCHANT),
    ("Carol Wanjiku", Participant.Role.FREELANCER),
]

# (source_idx, dest_idx, amount, memo, description)  -> >=3 successful txs
DEMO_PAYMENTS = [
    (0, 1, "100.0000000", "LinkPay demo 1", "Team A pays team B (XLM)"),
    (1, 2, "50.0000000", "LinkPay demo 2", "Team B pays team C (XLM)"),
    (2, 0, "25.0000000", "LinkPay demo 3", "Team C pays team A (XLM)"),
    (0, 2, "10.0000000", "LinkPay demo 4", "Team A pays team C (XLM)"),
]


class Command(BaseCommand):
    help = "Seed Stellar Testnet team accounts and run >=3 real testnet payments."

    def add_arguments(self, parser):
        parser.add_argument("--names", type=str, default="", help="Comma-separated team names.")
        parser.add_argument("--reset", action="store_true", help="Delete existing stellar demo data first.")

    def handle(self, *args, **options):
        if options["reset"]:
            self.stdout.write("Resetting stellar demo data...")
            StellarTransaction.objects.all().delete()
            Participant.objects.all().delete()
            StellarAccount.objects.all().delete()

        team = DEFAULT_TEAM
        if options["names"].strip():
            names = [n.strip() for n in options["names"].split(",") if n.strip()]
            team = [(n, Participant.Role.INDIVIDUAL) for n in names] or DEFAULT_TEAM

        participants = [self._ensure_participant(name, role, idx) for idx, (name, role) in enumerate(team)]
        self.stdout.write(self.style.SUCCESS(f"Prepared {len(participants)} team test participants."))

        created_txs = []
        for src_idx, dst_idx, amount, memo, description in DEMO_PAYMENTS:
            src = participants[src_idx % len(participants)]
            dst = participants[dst_idx % len(participants)]
            if src.id == dst.id:
                continue
            src_account = src.stellar_account
            dst_account = dst.stellar_account
            self.stdout.write(
                f"Submitting {amount} XLM  {src.name} -> {dst.name}  ({src_account.public_key[:6]}… -> {dst_account.public_key[:6]}…)"
            )
            tx = record_payment(
                source_account_obj=src_account,
                destination_public_key=dst_account.public_key,
                destination_participant=dst,
                source_participant=src,
                amount=Decimal(amount),
                memo=memo,
                description=description,
            )
            created_txs.append(tx)
            style = self.style.SUCCESS if tx.status == StellarTransaction.Status.SUCCESSFUL else self.style.ERROR
            self.stdout.write(style(f"  status={tx.status} hash={tx.stellar_hash or '(none)'}"))
            if tx.explorer_url:
                self.stdout.write(f"  explorer: {tx.explorer_url}")

        self._write_evidence(participants)

        ok = sum(1 for t in created_txs if t.status == StellarTransaction.Status.SUCCESSFUL)
        total_ok = StellarTransaction.objects.filter(status=StellarTransaction.Status.SUCCESSFUL).count()
        self.stdout.write(self.style.SUCCESS(f"Done. {ok} new successful + {total_ok} total successful testnet transactions."))

    # -- helpers ------------------------------------------------------------

    def _ensure_participant(self, name: str, role: str, idx: int) -> Participant:
        existing = Participant.objects.filter(name=name).first()
        if existing and existing.stellar_account:
            return existing

        kp = create_keypair()
        account = StellarAccount.objects.create(
            public_key=kp.public_key,
            label=f"{name} testnet account",
            is_testnet=True,
        )
        account.set_secret(kp.secret)
        account.save(update_fields=["encrypted_secret"])

        self.stdout.write(f"Funding {name} via Friendbot: {kp.public_key}")
        funded = fund_with_friendbot(kp.public_key)
        if funded:
            account.funded = True
            account.funded_at = timezone.now()
            account.save(update_fields=["funded", "funded_at"])
        else:
            self.stderr.write(self.style.WARNING(f"Friendbot did not fund {kp.public_key}; continuing."))

        participant, _ = Participant.objects.update_or_create(
            name=name,
            defaults={
                "role": role,
                "is_team_test_account": True,
                "stellar_account": account,
                "email": f"{name.split()[0].lower()}.team@linkpay.test",
            },
        )
        return participant

    def _write_evidence(self, participants):
        txs = StellarTransaction.objects.filter(status=StellarTransaction.Status.SUCCESSFUL).order_by("created_at")
        evidence = {
            "generated_at": timezone.now().isoformat(),
            "network": NETWORK_NAME,
            "horizon_url": HORIZON_URL,
            "explorer_base": EXPLORER_BASE,
            "successful_transaction_count": txs.count(),
            "participants": ParticipantSerializer(participants, many=True).data,
            "transactions": StellarTransactionSerializer(txs, many=True).data,
            "balances": {
                p.name: get_xlm_balance(p.stellar_account.public_key) if p.stellar_account else None
                for p in participants
            },
        }

        backend_docs = Path(settings.BASE_DIR) / "docs"
        backend_docs.mkdir(parents=True, exist_ok=True)
        (backend_docs / "stellar-demo-evidence.json").write_text(json.dumps(evidence, indent=2, default=str))

        md = self._evidence_markdown(evidence)
        (backend_docs / "STELLAR_TESTNET_EVIDENCE.md").write_text(md)

        # Public static fallback for the frontend demo page.
        frontend_public = Path(settings.BASE_DIR).parent / "linkpay-frontend" / "public"
        if frontend_public.exists():
            (frontend_public / "stellar-demo.json").write_text(json.dumps(evidence, indent=2, default=str))

        self.stdout.write(self.style.SUCCESS(f"Evidence written to {backend_docs}/STELLAR_TESTNET_EVIDENCE.md"))

    def _evidence_markdown(self, evidence) -> str:
        lines = [
            "# LinkPay — Stellar Testnet Evidence",
            "",
            f"- **Network:** {evidence['network']}",
            f"- **Horizon:** {evidence['horizon_url']}",
            f"- **Explorer:** {evidence['explorer_base']}",
            f"- **Generated:** {evidence['generated_at']}",
            f"- **Successful transactions:** {evidence['successful_transaction_count']}",
            "",
            "## Team test accounts",
            "",
            "| Participant | Role | LinkPay ID | Stellar public key | Explorer |",
            "|---|---|---|---|---|",
        ]
        for p in evidence["participants"]:
            key = p.get("stellar_public_key") or ""
            lines.append(
                f"| {p['name']} | {p['role']} | {p['linkpay_id']} | `{key}` | "
                f"[account]({evidence['explorer_base']}/account/{key}) |"
            )
        lines += ["", "## Successful testnet transactions", "",
                  "| # | Amount | Asset | From | To | Memo | Tx hash | Explorer |",
                  "|---|---|---|---|---|---|---|---|"]
        for i, t in enumerate(evidence["transactions"], 1):
            lines.append(
                f"| {i} | {t['amount']} | {t['asset_code']} | {t['source_label']} | {t['destination_label']} | "
                f"{t['memo']} | `{t['stellar_hash']}` | [view tx]({t['explorer_url']}) |"
            )
        lines += ["", "## On-chain balances (XLM)", ""]
        for name, bal in evidence["balances"].items():
            lines.append(f"- **{name}:** {bal}")
        lines.append("")
        return "\n".join(lines)
