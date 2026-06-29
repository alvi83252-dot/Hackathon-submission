import os

import httpx

BASE_URL = "https://api.validator.dev.digik.cantor8.tech/api/validator/v0/admin/external-party/topology/submit"

TOKEN = ""  # filled at runtime

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json",
}

topology_txs = [
    "CowBCAEQARqFAQqCAQpEMTIyMGUzY2Y4YWMzMTljNjk2ZDA2ZDBmMTFmYWEzZjczYmJlYzQxMTlhNzk0MWVmZTNmZGE2NmEzNjVhOTRhMDVlY2ISOBAEGiwwKjAFBgMrZXADIQAu0GdvxVUFzGw8W2nieoN0IBMsJ3RhipAYz7isIouE6ioEAQMEBTABIgAQHg==",
    "Cr4BCAEQARq3AUq0AQpVaGFja2F0aG9uLXBhcnR5OjoxMjIwZTNjZjhhYzMxOWM2OTZkMDZkMGYxMWZhYTNmNzNiYmVjNDExOWE3OTQxZWZlM2ZkYTY2YTM2NWE5NGEwNWVjYhABGlkKVWNhbnRvcjgtZGlnaWstMTo6MTIyMDRlOTRjMGU0NDljMGVmY2QyNzBkZDFlNjgyNTljMzY0NzFjZWJlZjEzMmU1YzdkZmMyNzUwZmU4YzllZWQ3N2YQAhAe",
    "Cp4BCAEQARqXAYIBkwEKVWhhY2thdGhvbi1wYXJ0eTo6MTIyMGUzY2Y4YWMzMTljNjk2ZDA2ZDBmMTFmYWEzZjczYmJlYzQxMTlhNzk0MWVmZTNmZGE2NmEzNjVhOTRhMDVlY2IYASI4EAQaLDAqMAUGAytlcAMhAC7QZ2/FVQXMbDxbaeJ6g3QgEywndGGKkBjPuKwii4TqKgQBAwQFMAEQHg==",
]


def get_token() -> str:
    response = httpx.post(
        "https://auth.dev.digik.cantor8.tech/realms/master/protocol/openid-connect/token",
        data={
            "grant_type": "client_credentials",
            "client_id": os.environ.get("CANTON_CLIENT_ID", "testtest"),
            "client_secret": os.environ.get("CANTON_CLIENT_SECRET", ""),
        },
        verify=False,
    )
    response.raise_for_status()
    return response.json()["access_token"]


if __name__ == "__main__":
    token = get_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    for tx in topology_txs:
        body = {"signed_topology_txs": [tx]}

        print("Submitting topology tx...")
        response = httpx.post(BASE_URL, headers=headers, json=body, verify=False)

        print("Status:", response.status_code)
        print("Response:", response.text)
        print("-" * 60)
