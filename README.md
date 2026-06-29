# Canton Low-Level Lab — Hackathon Submission

Python scripts for **Canton DevNet external-party onboarding** on the UK AI Agent Hackathon low-level lab. Replaces manual Postman flows with automated, correctly formatted API calls.

**Validator base URL:** `https://api.validator.dev.digik.cantor8.tech/api/validator`  
**Auth (Keycloak):** `https://auth.dev.digik.cantor8.tech/realms/master/protocol/openid-connect/token`

---

## Completed flow

| Step | Script | Status |
|------|--------|--------|
| 1. JWT authentication | `get_token.py` | Done |
| 2. Topology generate → sign → submit | `canton_topology.py` | Done |
| 3. Setup proposal accept (wallet activation) | `canton_setup_accept.py` | Done |
| 4. CC transfer send | `canton_send.py` | Done |

---

## Our party (proof of completion)

| Field | Value |
|-------|-------|
| **Party ID** | `hackathon-party-2::1220fab724ccdba8be1cc8d8020b853f297de923f5b6329883776069f0c61b9f8c5b` |
| **Public key (hex)** | `c64b2e954e06b81353c963312662adf5c3724bac0e226c7de9be167fb16c74b9` |
| **TransferPreapproval ID** | `000a6a6dc2af6afb54db34cb4ec4916375fdcb5d6431c9093fa08c2d785c088af6ca121220edb2f7924c79eac29f4626159a35a267cd0a3004d4cc4878338ea6d087a71f98` |
| **Transfer update ID** | `1220ab16ddcc926101d0346896bfaa52c79b22158f2057153ef69c5921fe82369a1a` |
| **Balance (after funding)** | ~99.98 CC available |

---

## Quick start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure credentials

Copy the example env file and fill in your lab credentials:

```bash
cp .env.example .env
```

Required variables:

- `CANTON_CLIENT_ID` / `CANTON_CLIENT_SECRET` — Keycloak client credentials
- `CANTON_PARTY_ID` — your onboarded party ID
- `CANTON_PUBLIC_KEY_HEX` / `CANTON_PRIVATE_KEY_HEX` — Ed25519 key pair
- `CANTON_RECEIVER_PARTY_ID` — for transfers (receiver must have TransferPreapproval)

### 3. Run the scripts in order

```bash
# Optional: test JWT
python get_token.py

# Step 1 — onboard external party (topology)
python canton_topology.py

# Step 2 — accept setup proposal (activate wallet)
python canton_setup_accept.py

# Step 3 — send Canton Coin
python canton_send.py
```

---

## Scripts

### `get_token.py`

Fetches a JWT access token from Keycloak using `client_credentials` grant. Uses `verify=False` for the dev SSL certificate.

### `canton_topology.py`

Full topology onboarding:

1. Fetch JWT
2. `POST /v0/admin/external-party/topology/generate`
3. Extract hashes from `topology_txs`
4. Sign each hash with Ed25519 (PyCryptodome RFC8032)
5. **Submit all 3 topology transactions in one batch request**

> **Important:** Topology txs must be submitted together in a single request, not one at a time.

### `canton_setup_accept.py`

Wallet activation flow:

1. `POST /v0/admin/external-party/setup-proposal`
2. `POST /v0/admin/external-party/setup-proposal/prepare-accept`
3. Sign `tx_hash`
4. `POST /v0/admin/external-party/setup-proposal/submit-accept`
5. `GET /v0/admin/external-party/balance`

### `canton_send.py`

Canton Coin transfer:

1. `POST /v0/admin/external-party/transfer-preapproval/prepare-send`
2. Sign `tx_hash`
3. `POST /v0/admin/external-party/transfer-preapproval/submit-send`
4. `GET /v0/admin/external-party/balance`

Receiver must have completed setup-proposal accept (TransferPreapproval).

### `generate_keys.py`

Utility to generate RSA or Ed25519 key pairs for lab exercises.

---

## API endpoints used

```
POST /v0/admin/external-party/topology/generate
POST /v0/admin/external-party/topology/submit
POST /v0/admin/external-party/setup-proposal
POST /v0/admin/external-party/setup-proposal/prepare-accept
POST /v0/admin/external-party/setup-proposal/submit-accept
GET  /v0/admin/external-party/balance
POST /v0/admin/external-party/transfer-preapproval/prepare-send
POST /v0/admin/external-party/transfer-preapproval/submit-send
GET  /v0/admin/transfer-preapprovals
```

---

## Request body formats (avoid malformed bodies)

### Topology submit

```json
{
  "public_key": "<hex-ed25519-public-key>",
  "signed_topology_txs": [
    { "topology_tx": "<base64>", "signed_hash": "<hex>" },
    { "topology_tx": "<base64>", "signed_hash": "<hex>" },
    { "topology_tx": "<base64>", "signed_hash": "<hex>" }
  ]
}
```

`public_key` must be at the **top level**, not inside each array item.

### Setup / transfer submit-accept & submit-send

Requires a `submission` wrapper:

```json
{
  "submission": {
    "party_id": "<party-id>",
    "transaction": "<base64-from-prepare>",
    "signed_tx_hash": "<hex-signature>",
    "public_key": "<hex-public-key>"
  }
}
```

---

## Key lessons

1. **Dev SSL** — use `verify=False` on all HTTPS requests to `*.cantor8.tech`
2. **Fresh Ed25519 keys** — each new party needs a new key pair; reusing keys causes topology tx1 failures
3. **Batch topology submit** — submit tx1+tx2+tx3 in one request (official Splice format)
4. **Ed25519 signing** — sign the hex `hash` / `tx_hash` bytes with PyCryptodome `eddsa` RFC8032
5. **Transfer receiver** — must have TransferPreapproval; list via `GET /v0/admin/transfer-preapprovals`
6. **Transfers are async** — balance may not update immediately after `submit-send`

---

## Project structure

```
.
├── README.md
├── requirements.txt
├── .env.example
├── get_token.py
├── canton_topology.py
├── canton_setup_accept.py
├── canton_send.py
├── generate_keys.py
└── submit_topology.py
```

---

## Dependencies

- Python 3.10+
- `requests` — HTTP client
- `httpx` — HTTP client (topology script)
- `pycryptodome` — Ed25519 signing (RFC8032)
- `cryptography` — key generation utilities

---

## Security

Do **not** commit `.env` or private keys. Use environment variables for all secrets.

---

## Hackathon

UK AI Agent Hackathon — Canton Low-Level Lab  
Repository: [alvi83252-dot/Hackathon-submission](https://github.com/alvi83252-dot/Hackathon-submission)
