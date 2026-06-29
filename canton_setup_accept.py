"""
Canton DevNet external-party setup-proposal accept flow.

Steps:
  1. Fetch JWT (Keycloak client credentials)
  2. POST /setup-proposal
  3. POST /setup-proposal/prepare-accept
  4. Sign tx_hash with Ed25519
  5. POST /setup-proposal/submit-accept
  6. GET /external-party/wallet (if available)
  7. GET /external-party/balance
"""

from __future__ import annotations

import binascii
import json
import logging
import os
import sys
from typing import Any

import requests
import urllib3
from Crypto.PublicKey import ECC
from Crypto.Signature import eddsa

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

AUTH_URL = os.environ.get(
    "CANTON_AUTH_URL",
    "https://auth.dev.digik.cantor8.tech/realms/master/protocol/openid-connect/token",
)
VALIDATOR_API = os.environ.get(
    "CANTON_VALIDATOR_API",
    "https://api.validator.dev.digik.cantor8.tech/api/validator",
)
CLIENT_ID = os.environ.get("CANTON_CLIENT_ID", "testtest")
CLIENT_SECRET = os.environ.get("CANTON_CLIENT_SECRET", "")
PARTY_ID = os.environ.get(
    "CANTON_PARTY_ID",
    "hackathon-party-2::1220fab724ccdba8be1cc8d8020b853f297de923f5b6329883776069f0c61b9f8c5b",
)
PUBLIC_KEY_HEX = os.environ.get("CANTON_PUBLIC_KEY_HEX", "")
PRIVATE_KEY_HEX = os.environ.get("CANTON_PRIVATE_KEY_HEX", "")
VERIFY_SSL = os.environ.get("CANTON_VERIFY_SSL", "false").lower() in ("1", "true", "yes")
TIMEOUT = int(os.environ.get("CANTON_HTTP_TIMEOUT", "120"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("canton_setup_accept")


def redact(data: Any) -> Any:
    if isinstance(data, dict):
        return {
            k: ("<redacted>" if k in ("access_token", "token") else redact(v))
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [redact(item) for item in data]
    return data


def log_json(step: str, response: requests.Response) -> None:
    log.info("[%s] HTTP %s", step, response.status_code)
    try:
        body = response.json()
        log.info("[%s] Response JSON:\n%s", step, json.dumps(redact(body), indent=2))
    except ValueError:
        log.info("[%s] Response text: %s", step, response.text)


def fail(step: str, response: requests.Response) -> None:
    log_json(step, response)
    log.error("Step failed: %s", step)
    sys.exit(1)


def fetch_token(session: requests.Session) -> str:
    log.info("Fetching JWT from Keycloak")
    response = session.post(
        AUTH_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        },
        timeout=TIMEOUT,
    )
    log_json("token", response)
    if not response.ok:
        fail("token", response)
    token = response.json()["access_token"]
    log.info("JWT acquired (%d chars)", len(token))
    return token


def sign_hash(private_key_hex: str, hash_hex: str) -> str:
    seed = binascii.unhexlify(private_key_hex)
    private_key = ECC.construct(curve="Ed25519", seed=seed)
    signer = eddsa.new(private_key, "rfc8032")
    signature = signer.sign(binascii.unhexlify(hash_hex)).hex()
    log.info("Signed hash %s... -> %s...", hash_hex[:16], signature[:16])
    return signature


def main() -> None:
    log.info("=== Canton setup-proposal accept ===")
    log.info("Validator API: %s", VALIDATOR_API)
    log.info("Party ID: %s", PARTY_ID)
    log.info("Public key: %s", PUBLIC_KEY_HEX)

    session = requests.Session()
    session.verify = VERIFY_SSL

    token = fetch_token(session)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    # Step 1: create setup proposal
    setup_url = f"{VALIDATOR_API}/v0/admin/external-party/setup-proposal"
    setup_body = {
        "user_party_id": PARTY_ID,
        "party_id": PARTY_ID,
        "public_key": PUBLIC_KEY_HEX,
    }
    log.info("POST %s", setup_url)
    log.debug("Request body: %s", json.dumps(setup_body, indent=2))
    setup_resp = session.post(setup_url, headers=headers, json=setup_body, timeout=TIMEOUT)
    log_json("setup-proposal", setup_resp)
    if not setup_resp.ok:
        fail("setup-proposal", setup_resp)

    setup_data = setup_resp.json()
    contract_id = setup_data.get("contract_id")
    if not contract_id:
        log.error("setup-proposal response missing contract_id")
        sys.exit(1)
    log.info("Setup proposal contract_id: %s", contract_id)

    # Step 2: prepare accept
    prepare_url = f"{VALIDATOR_API}/v0/admin/external-party/setup-proposal/prepare-accept"
    prepare_body = {
        "contract_id": contract_id,
        "user_party_id": PARTY_ID,
    }
    log.info("POST %s", prepare_url)
    prepare_resp = session.post(prepare_url, headers=headers, json=prepare_body, timeout=TIMEOUT)
    log_json("prepare-accept", prepare_resp)
    if not prepare_resp.ok:
        fail("prepare-accept", prepare_resp)

    prepare_data = prepare_resp.json()
    tx_hash = prepare_data.get("tx_hash") or prepare_data.get("hash")
    transaction = prepare_data.get("transaction")
    if not tx_hash:
        log.error("prepare-accept response missing tx_hash/hash")
        sys.exit(1)
    if not transaction:
        log.error("prepare-accept response missing transaction")
        sys.exit(1)
    log.info("Prepare-accept hash: %s", tx_hash)

    # Step 3: sign hash
    signed_hash = sign_hash(PRIVATE_KEY_HEX, tx_hash)

    # Step 4: submit accept (official API uses submission wrapper + transaction)
    submit_url = f"{VALIDATOR_API}/v0/admin/external-party/setup-proposal/submit-accept"
    submit_body = {
        "public_key": PUBLIC_KEY_HEX,
        "signed_hash": signed_hash,
        "submission": {
            "party_id": PARTY_ID,
            "transaction": transaction,
            "signed_tx_hash": signed_hash,
            "public_key": PUBLIC_KEY_HEX,
        },
    }
    log.info("POST %s", submit_url)
    submit_resp = session.post(submit_url, headers=headers, json=submit_body, timeout=TIMEOUT)
    log_json("submit-accept", submit_resp)
    if not submit_resp.ok:
        fail("submit-accept", submit_resp)

    submit_data = submit_resp.json()
    wallet_id = submit_data.get("transfer_preapproval_contract_id", "")

    # Step 5: wallet endpoint (lab path; may not exist on all validators)
    wallet_url = f"{VALIDATOR_API}/v0/admin/external-party/wallet"
    log.info("GET %s", wallet_url)
    wallet_resp = session.get(
        wallet_url,
        headers=headers,
        params={"party_id": PARTY_ID},
        timeout=TIMEOUT,
    )
    log_json("wallet", wallet_resp)
    if wallet_resp.ok:
        wallet_data = wallet_resp.json()
        wallet_id = (
            wallet_data.get("wallet_id")
            or wallet_data.get("id")
            or wallet_data.get("transfer_preapproval_contract_id")
            or wallet_id
        )
    else:
        log.warning(
            "Wallet endpoint returned HTTP %s; using transfer_preapproval_contract_id if present",
            wallet_resp.status_code,
        )

    # Step 6: balance
    balance_url = f"{VALIDATOR_API}/v0/admin/external-party/balance"
    log.info("GET %s?party_id=%s", balance_url, PARTY_ID)
    balance_resp = session.get(
        balance_url,
        headers=headers,
        params={"party_id": PARTY_ID},
        timeout=TIMEOUT,
    )
    log_json("balance", balance_resp)
    if not balance_resp.ok:
        fail("balance", balance_resp)

    balance_data = balance_resp.json()
    balance = (
        balance_data.get("total_available_coin")
        or balance_data.get("total_unlocked_coin")
        or balance_data.get("balance")
        or balance_data
    )

    print("\n=== RESULT ===")
    print(f"Wallet ID: {wallet_id or '(see submit-accept / balance response)'}")
    print(f"Balance:   {balance}")
    print(f"Party ID:  {PARTY_ID}")
    log.info("=== Flow completed successfully ===")


if __name__ == "__main__":
    main()
