"""Sign in with Google: off until a Client ID is set, only for e-mails that already have a Cora login."""
from app.modules.auth import google

CID = "1234-abc.apps.googleusercontent.com"


def token(email: str) -> str:
    """A stand-in Google ID token carrying the e-mail Google would vouch for (long enough for the schema)."""
    return f"ok|{email}|" + "x" * 20


async def fake_verify(credential: str, client_id: str) -> str:
    assert client_id == CID
    kind, email, _ = credential.split("|", 2)
    if kind != "ok":
        raise google.GoogleTokenError("bad_token")
    return email.lower()


async def test_google_sign_in(client, admin, sales, monkeypatch):
    _, h = admin
    # off by default: nothing on the sign-in page, the endpoint refuses
    assert (await client.get("/auth/options")).json() == {"google_client_id": None}
    r = await client.post("/auth/google", json={"credential": token("sales@cora.uz")})
    assert r.status_code == 401 and r.json()["error"]["code"] == "google_off"

    assert (await client.put("/settings/google_client_id", json={"value": CID}, headers=h)).status_code == 200
    assert (await client.get("/auth/options")).json() == {"google_client_id": CID}
    assert (await client.get("/security/overview", headers=h)).json()["policy"]["google_client_id"] == CID

    monkeypatch.setattr(google, "verify", fake_verify)
    # a known e-mail (any case) gets tokens like a password login
    r = await client.post("/auth/google", json={"credential": token("SALES@cora.uz")})
    assert r.status_code == 200, r.text
    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.json()["user"]["email"] == "sales@cora.uz"
    # a Google account with no Cora login stays out
    r = await client.post("/auth/google", json={"credential": token("stranger@gmail.com")})
    assert r.status_code == 401 and r.json()["error"]["code"] == "google_no_account"
    # a token Google does not confirm
    r = await client.post("/auth/google", json={"credential": "bad|sales@cora.uz|" + "x" * 20})
    assert r.status_code == 401 and r.json()["error"]["code"] == "google_invalid"
