"""
Canton DevNet external-party topology onboarding.

Flow: generate -> extract hashes -> sign -> submit tx1 -> tx2 -> tx3

Uses the official Splice signing method (PyCryptodome Ed25519 RFC8032).
"""

from __future__ import annotations

import argparse
import binascii
import json
import logging
import os
import sys
from dataclasses import dataclass
from typing import Any

import httpx
from Crypto.PublicKey import ECC
from Crypto.Signature import eddsa

AUTH_URL = os.environ.get(
    "CANTON_AUTH_URL",
    "https://auth.dev.digik.cantor8.tech/realms/master/protocol/openid-connect/token",
)
VALIDATOR_BASE = os.environ.get(
    "CANTON_VALIDATOR_BASE",
    "https://api.validator.dev.digik.cantor8.tech",
)
CLIENT_ID = os.environ.get("CANTON_CLIENT_ID", "testtest")
CLIENT_SECRET = os.environ.get("CANTON_CLIENT_SECRET", "")
PARTY_HINT = os.environ.get("CANTON_PARTY_HINT", "hackathon-party-2")
PUBLIC_KEY_HEX = os.environ.get("CANTON_PUBLIC_KEY_HEX", "")
PRIVATE_KEY_HEX = os.environ.get("CANTON_PRIVATE_KEY_HEX", "")
VERIFY_SSL = os.environ.get("CANTON_VERIFY_SSL", "false").lower() in ("1", "true", "yes")

CONTINUE_ON_ALREADY_SUBMITTED = os.environ.get(
    "CANTON_CONTINUE_ON_DUPLICATE", "false"
).lower() in ("1", "true", "yes")

GENERATE_PATH = "/api/validator/v0/admin/external-party/topology/generate"
SUBMIT_PATH = "/api/validator/v0/admin/external-party/topology/submit"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("canton_topology")


@dataclass
class TopologyTx:
    index: int
    topology_tx: str
    hash_hex: str
    signed_hash: str = ""


class CantonTopologyClient:
    def __init__(self) -> None:
        self._client = httpx.Client(verify=VERIFY_SSL, timeout=120.0)
        self._token = ""

    def close(self) -> None:
        self._client.close()

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

    def fetch_token(self) -> str:
        log.info("Fetching JWT from %s", AUTH_URL)
        response = self._client.post(
            AUTH_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
            },
        )
        self._log_response("token", response)
        response.raise_for_status()
        self._token = response.json()["access_token"]
        log.info("JWT acquired (%d chars)", len(self._token))
        return self._token

    def generate_topology(self, party_hint: str, public_key_hex: str) -> dict[str, Any]:
        url = f"{VALIDATOR_BASE}{GENERATE_PATH}"
        body = {"party_hint": party_hint, "public_key": public_key_hex}
        log.info("Generating topology for party_hint=%r", party_hint)
        log.debug("Generate request body: %s", json.dumps(body))
        response = self._client.post(url, headers=self._auth_headers(), json=body)
        self._log_response("generate", response)
        response.raise_for_status()
        data = response.json()
        log.info("Generated party_id=%s with %d topology tx(s)", data.get("party_id"), len(data.get("topology_txs", [])))
        return data

    def submit_topology_txs(
        self,
        txs: list[TopologyTx],
        public_key_hex: str,
    ) -> dict[str, Any]:
        url = f"{VALIDATOR_BASE}{SUBMIT_PATH}"
        body = {
            "public_key": public_key_hex,
            "signed_topology_txs": [
                {
                    "topology_tx": tx.topology_tx,
                    "signed_hash": tx.signed_hash,
                }
                for tx in txs
            ],
        }
        log.info(
            "Submitting topology txs %s in one request (official Splice batch format)",
            " -> ".join(str(tx.index) for tx in txs),
        )
        log.debug("Submit request body: %s", json.dumps(body, indent=2))
        response = self._client.post(url, headers=self._auth_headers(), json=body)
        self._log_response("submit-all", response)
        if not response.is_success:
            self._raise_with_body(response)
        data = response.json()
        log.info("All topology txs submitted successfully: %s", json.dumps(data))
        return data

    @staticmethod
    def _log_response(step: str, response: httpx.Response) -> None:
        log.info("[%s] HTTP %s", step, response.status_code)
        try:
            body = response.json()
            redacted = CantonTopologyClient._redact_sensitive(body)
            log.info("[%s] Response JSON:\n%s", step, json.dumps(redacted, indent=2))
        except Exception:
            log.info("[%s] Response text: %s", step, response.text)

    @staticmethod
    def _redact_sensitive(data: Any) -> Any:
        if isinstance(data, dict):
            return {
                k: ("<redacted>" if k == "access_token" else CantonTopologyClient._redact_sensitive(v))
                for k, v in data.items()
            }
        if isinstance(data, list):
            return [CantonTopologyClient._redact_sensitive(item) for item in data]
        return data

    @staticmethod
    def _maybe_already_submitted(response: httpx.Response) -> bool:
        if response.status_code not in (400, 409):
            return False
        text = response.text.lower()
        markers = (
            "already",
            "duplicate",
            "failed to determine party id",
            "partytoparticipant",
        )
        return any(m in text for m in markers)

    @staticmethod
    def _raise_with_body(response: httpx.Response) -> None:
        detail = response.text
        try:
            detail = json.dumps(response.json(), indent=2)
        except Exception:
            pass
        raise httpx.HTTPStatusError(
            f"Request failed with HTTP {response.status_code}:\n{detail}",
            request=response.request,
            response=response,
        )


def load_signer(private_key_hex: str) -> eddsa.EdDSASS02519:
    if len(private_key_hex) != 64:
        raise ValueError("Ed25519 private key must be 32 bytes (64 hex chars)")
    seed = binascii.unhexlify(private_key_hex)
    private_key = ECC.construct(curve="Ed25519", seed=seed)
    return eddsa.new(private_key, "rfc8032")


def sign_hash(signer: eddsa.EdDSASS02519, hash_hex: str) -> str:
    hash_bytes = binascii.unhexlify(hash_hex)
    signature = signer.sign(hash_bytes).hex()
    log.info("Signed hash %s... -> %s...", hash_hex[:16], signature[:16])
    return signature


def extract_topology_txs(generate_response: dict[str, Any]) -> list[TopologyTx]:
    txs = generate_response.get("topology_txs")
    if not txs:
        raise ValueError(f"Generate response missing topology_txs: {generate_response}")
    if len(txs) != 3:
        log.warning("Expected 3 topology transactions, got %d", len(txs))

    result: list[TopologyTx] = []
    for i, item in enumerate(txs, start=1):
        topology_tx = item.get("topology_tx")
        hash_hex = item.get("hash")
        if not topology_tx or not hash_hex:
            raise ValueError(f"Topology tx {i} missing topology_tx or hash: {item}")
        result.append(TopologyTx(index=i, topology_tx=topology_tx, hash_hex=hash_hex))
        log.info(
            "Tx %d: hash=%s topology_tx=%s...",
            i,
            hash_hex,
            topology_tx[:48],
        )
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Canton external-party topology onboarding")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force-submit all topology txs; do not stop on errors (still tries tx1->tx2->tx3)",
    )
    return parser.parse_args()


def run(force_submit: bool = False) -> int:
    continue_on_duplicate = CONTINUE_ON_ALREADY_SUBMITTED or force_submit

    log.info("=== Canton topology onboarding ===")
    if force_submit:
        log.info("Force submit enabled: will attempt tx1, tx2, tx3 regardless of errors")
    log.info("Validator: %s", VALIDATOR_BASE)
    log.info("Party hint: %s", PARTY_HINT)
    log.info("Public key: %s", PUBLIC_KEY_HEX)

    client = CantonTopologyClient()
    try:
        client.fetch_token()
        generate_data = client.generate_topology(PARTY_HINT, PUBLIC_KEY_HEX)
        party_id = generate_data.get("party_id", "<unknown>")
        log.info("Target party_id: %s", party_id)

        txs = extract_topology_txs(generate_data)
        signer = load_signer(PRIVATE_KEY_HEX)

        log.info("=== Signing %d hash(es) with Ed25519 RFC8032 ===", len(txs))
        for tx in txs:
            tx.signed_hash = sign_hash(signer, tx.hash_hex)

        log.info("=== Submitting topology transactions (tx1 + tx2 + tx3 batch) ===")
        try:
            result = client.submit_topology_txs(txs, PUBLIC_KEY_HEX)
        except httpx.HTTPStatusError as exc:
            log.error("Submit failed")
            log.error("%s", exc)
            return 1

        log.info("=== Submission summary ===")
        for tx in txs:
            log.info("  tx%d: ok", tx.index)

        log.info("=== All topology transactions submitted successfully ===")
        log.info("party_id: %s", result.get("party_id", party_id))
        return 0
    except httpx.HTTPStatusError as exc:
        log.error("HTTP error: %s", exc)
        return 1
    except Exception:
        log.exception("Unexpected error")
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    args = parse_args()
    force = args.force or os.environ.get("CANTON_FORCE_SUBMIT", "").lower() in ("1", "true", "yes")
    sys.exit(run(force_submit=force))
