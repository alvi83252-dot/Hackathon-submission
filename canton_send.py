"""
Canton DevNet external-party CC transfer via transfer-preapproval.

Steps:
  1. Fetch JWT (Keycloak client credentials)
  2. POST /transfer-preapproval/prepare-send
  3. Sign tx_hash with Ed25519
  4. POST /transfer-preapproval/submit-send
  5. GET /external-party/balance
"""

from __future__ import annotations

import binascii
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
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
RECEIVER_PARTY_ID = os.environ.get(
    "CANTON_RECEIVER_PARTY_ID",
    "<RECEIVER_PARTY_ID>",
)
AMOUNT = float(os.environ.get("CANTON_AMOUNT", "1.0"))
TRANSFER_NONCE = int(os.environ.get("CANTON_TRANSFER_NONCE", "0"))
PUBLIC_KEY_HEX = os.environ.get("CANTON_PUBLIC_KEY_HEX", "")
PRIVATE_KEY_HEX = os.environ.get("CANTON_PRIVATE_KEY_HEX", "")
VERIFY_SSL = os.environ.get("CANTON_VERIFY_SSL", "false").lower() in ("1", "true", "yes")
TIMEOUT = int(os.environ.get("CANTON_HTTP_TIMEOUT", "120"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("canton_send")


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
    if RECEIVER_PARTY_ID.startswith("<") or "REPLACE" in RECEIVER_PARTY_ID.upper():
        log.error(
            "Set CANTON_RECEIVER_PARTY_ID to a real receiver party before sending. "
            "Current value: %s",
            RECEIVER_PARTY_ID,
        )
        sys.exit(1)

    log.info("=== Canton CC transfer ===")
    log.info("Validator API: %s", VALIDATOR_API)
    log.info("Sender party_id: %s", PARTY_ID)
    log.info("Receiver: %s", RECEIVER_PARTY_ID)
    log.info("Amount: %s", AMOUNT)

    session = requests.Session()
    session.verify = VERIFY_SSL

    token = fetch_token(session)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    expires_at = (datetime.now(timezone.utc) + timedelta(hours=24)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    # Step 1: prepare-send (lab fields + official API fields)
    prepare_url = f"{VALIDATOR_API}/v0/admin/external-party/transfer-preapproval/prepare-send"
    prepare_body = {
        "party_id": PARTY_ID,
        "receiver": RECEIVER_PARTY_ID,
        "sender_party_id": PARTY_ID,
        "receiver_party_id": RECEIVER_PARTY_ID,
        "amount": AMOUNT,
        "expires_at": expires_at,
        "nonce": TRANSFER_NONCE,
    }
    log.info("POST %s", prepare_url)
    log.debug("Request body: %s", json.dumps(prepare_body, indent=2))
    prepare_resp = session.post(prepare_url, headers=headers, json=prepare_body, timeout=TIMEOUT)
    log_json("prepare-send", prepare_resp)
    if not prepare_resp.ok:
        fail("prepare-send", prepare_resp)

    prepare_data = prepare_resp.json()
    tx_hash = prepare_data.get("tx_hash") or prepare_data.get("hash")
    transaction = prepare_data.get("transaction")
    if not tx_hash:
        log.error("prepare-send response missing tx_hash/hash")
        sys.exit(1)
    if not transaction:
        log.error("prepare-send response missing transaction")
        sys.exit(1)
    log.info("Prepare-send hash: %s", tx_hash)

    # Step 2: sign hash
    signed_hash = sign_hash(PRIVATE_KEY_HEX, tx_hash)

    # Step 3: submit-send (flat fields + official submission wrapper)
    submit_url = f"{VALIDATOR_API}/v0/admin/external-party/transfer-preapproval/submit-send"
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
    log_json("submit-send", submit_resp)
    if not submit_resp.ok:
        fail("submit-send", submit_resp)

    submit_data = submit_resp.json()
    log.info("Transfer submitted. update_id=%s", submit_data.get("update_id"))

    # Step 4: balance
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
    balance = balance_data.get("total_available_coin", balance_data)

    print("\n=== RESULT ===")
    print(f"Sender:    {PARTY_ID}")
    print(f"Receiver:  {RECEIVER_PARTY_ID}")
    print(f"Amount:    {AMOUNT}")
    print(f"Update ID: {submit_data.get('update_id', 'n/a')}")
    print(f"Balance:   {balance}")
    log.info("=== Transfer flow completed successfully ===")


if __name__ == "__main__":
    main()
