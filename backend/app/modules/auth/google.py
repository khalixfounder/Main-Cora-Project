"""Sign in with Google: the browser gets an ID token from Google, we ask Google whether it is real.

Only people who already have a Cora login can come in this way: the Google e-mail must be a user's e-mail.
The Client ID lives in Settings (google_client_id); empty means the button is off.
"""

import httpx

TOKENINFO = "https://oauth2.googleapis.com/tokeninfo"
ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


class GoogleTokenError(Exception):
    pass


async def verify(credential: str, client_id: str) -> str:
    """The verified e-mail of a Google ID token meant for our Client ID."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(TOKENINFO, params={"id_token": credential})
    except httpx.HTTPError as exc:
        raise GoogleTokenError("google_unreachable") from exc
    if r.status_code != 200:
        raise GoogleTokenError("bad_token")
    info = r.json()
    if info.get("aud") != client_id or info.get("iss") not in ISSUERS:
        raise GoogleTokenError("wrong_audience")
    if str(info.get("email_verified")).lower() != "true" or not info.get("email"):
        raise GoogleTokenError("email_not_verified")
    return str(info["email"]).strip().lower()
