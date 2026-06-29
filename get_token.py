import os

import httpx

url = os.environ.get(
    "CANTON_AUTH_URL",
    "https://auth.dev.digik.cantor8.tech/realms/master/protocol/openid-connect/token",
)

data = {
    "grant_type": "client_credentials",
    "client_id": os.environ.get("CANTON_CLIENT_ID", "testtest"),
    "client_secret": os.environ.get("CANTON_CLIENT_SECRET", ""),
}

response = httpx.post(url, data=data, verify=False)
response.raise_for_status()

token = response.json()["access_token"]
print(token)

headers = {"Authorization": f"Bearer {token}"}
