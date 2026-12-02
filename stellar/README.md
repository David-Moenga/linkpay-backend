# Stellar blockchain integration (`stellar` app)

Implements SRS **FR-16** and SAD **§8** for LinkPay.

## What it does

- **Stellar Testnet** only (Horizon `https://horizon-testnet.stellar.org`, network passphrase
  `Test SDF Network ; September 2015`).
- Creates/associates Stellar accounts, funds testnet accounts via **Friendbot**.
- Builds, signs and submits **payment** transactions; **verifies** results against Horizon;
  stores the **transaction hash**, ledger, fee and **explorer URL**
  (`https://stellar.expert/explorer/testnet/tx/<hash>`).
- Keeps blockchain records (`StellarTransaction`) **separate** from internal LinkPay ledger
  records (SAD §8.5).

## Security (SRS §13 / SAD §8.4, §10.7)

- **Private keys are never exposed to the frontend.**
- Secret seeds are **encrypted at rest** (Fernet, key derived from `DJANGO_SECRET_KEY`) in
  `StellarAccount.encrypted_secret`, never serialized by the API, and decrypted in-memory
  server-side only for signing. `encrypted_secret` is read-only in admin, restricted to
  superusers, and never returned by any endpoint.
- Signing is isolated from ordinary application logic (`stellar.service.submit_payment`).

## Data model

- `StellarAccount` — Stellar public key + encrypted secret, testnet flag, funded flag.
- `Participant` — simple participant profile (name, role, email, phone, LinkPay ID,
  links to `StellarAccount` and optional `User`).
- `StellarTransaction` — source/destination accounts + labels, amount, asset (native XLM),
  memo, status (`pending`/`successful`/`failed`), `stellar_hash`, `ledger`, `fee_charged`,
  `explorer_url`, `horizon_url`, timestamps.

## API (`/api/v1/stellar/`, public read-only testnet evidence)

| Endpoint | Description |
|---|---|
| `GET /api/v1/stellar/status/` | Network, Horizon, explorer, counts |
| `GET /api/v1/stellar/participants/` | Participant list |
| `GET /api/v1/stellar/participants/{id}/` | Participant profile + on-chain XLM balance |
| `GET /api/v1/stellar/participants/{id}/transactions/` | Participant's transactions |
| `GET /api/v1/stellar/transactions/` | Transaction list (amount, asset, labels, status, date/time, hash) |
| `GET /api/v1/stellar/transactions/{id}/` | Transaction detail |
| `POST /api/v1/stellar/transactions/send/` | Initiate a real Testnet payment (admin-only) |

## Seeding a demonstration (≥3 successful testnet transactions)

```bash
python manage.py seed_stellar_demo            # create 3 team test accounts + 4 real payments
python manage.py seed_stellar_demo --names "Amina,Brian,Carol"
python manage.py seed_stellar_demo --reset    # wipe and re-create
```

Creates team test accounts, funds them with Friendbot, submits **4** real native-XLM payments
across the accounts (≥3 required), verifies each on Horizon, and writes evidence to:

- `docs/STELLAR_TESTNET_EVIDENCE.md`
- `docs/stellar-demo-evidence.json`
- `linkpay-frontend/public/stellar-demo.json` (static fallback for the UI)

## Configuration (optional env)

```bash
STELLAR_HORIZON_URL=https://horizon-testnet.stellar.org
STELLAR_FRIENDBOT_URL=https://friendbot.stellar.org
STELLAR_EXPLORER_BASE=https://stellar.expert/explorer/testnet
```

## Frontend

- `/stellar` — responsive demo: participants + transaction list + explorer evidence.
- `/participants/{id}` — simple participant profile + transaction history.
