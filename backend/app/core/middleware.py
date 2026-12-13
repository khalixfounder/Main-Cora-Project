"""Protection on every response: security headers and a per-address request limit."""

import hashlib
import json
import time
from collections import defaultdict, deque

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings


def client_ip(forwarded: str | None, peer: str | None) -> str | None:
    """The caller's address. Only the hops our own proxies appended are trusted: anything further left
    was written by the client and could be anything."""
    hops = [h.strip() for h in (forwarded or "").split(",") if h.strip()]
    n = get_settings().trusted_proxies
    if hops and n > 0:
        return hops[-n] if len(hops) >= n else hops[0]
    return peer

HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    # The API only ever answers with data: nothing it returns may run scripts or be framed.
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'; base-uri 'none'"),
]
# The web app (served from the same address in the cloud): only its own scripts, no inline script,
# the outside frames it uses (an OpenStreetMap pin in chats, the Google sign-in button), never framed itself.
WEB_CSP = (b"content-security-policy",
           b"default-src 'self'; script-src 'self' https://accounts.google.com/gsi/client; "
           b"style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style; img-src 'self' data: blob:; "
           b"media-src 'self' blob:; connect-src 'self' https://accounts.google.com/gsi/; font-src 'self' data:; "
           b"frame-src https://www.openstreetmap.org https://accounts.google.com/gsi/; object-src 'none'; base-uri 'none'; "
           b"form-action 'self'; "
           b"frame-ancestors 'none'")
HSTS = (b"strict-transport-security", b"max-age=63072000; includeSubDomains")


class SecurityHeaders:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        https = scope.get("scheme") == "https" or any(
            k == b"x-forwarded-proto" and v == b"https" for k, v in scope.get("headers", []))

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                have = {k.lower() for k, _ in headers}
                web = not scope["path"].startswith("/api/")
                headers += [(WEB_CSP if web and h[0] == b"content-security-policy" else h)
                            for h in HEADERS if h[0] not in have]
                if https:
                    headers.append(HSTS)
                if scope["path"].startswith("/api/") and b"cache-control" not in have:
                    headers.append((b"cache-control", b"no-store"))  # company data never stays in a shared cache
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, wrapped)


class RateLimit:
    """A sliding one-minute window: per session token when signed in, per address otherwise (a quarter of the
    limit). In-process: enough for one API container."""

    def __init__(self, app: ASGIApp, per_minute: int) -> None:
        self.app, self.limit = app, per_minute
        self.hits: dict[str, deque] = defaultdict(deque)
        self.swept = time.monotonic()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.limit or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        now = time.monotonic()
        headers = dict(scope.get("headers", []))
        auth = headers.get(b"authorization", b"")
        if auth.startswith(b"Bearer ") and len(auth) > 40:
            # signed-in: counted per session token, so a whole office behind one address isn't throttled together
            key, limit = "t:" + hashlib.sha256(auth).hexdigest()[:24], self.limit
        else:
            fwd = headers.get(b"x-forwarded-for")
            ip = client_ip(fwd.decode("latin-1") if fwd else None, (scope.get("client") or ("?", 0))[0]) or "?"
            key, limit = "ip:" + ip, max(1, self.limit // 4)
        q = self.hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            retry = max(1, int(60 - (now - q[0])))
            body = json.dumps({"error": {"code": "too_many_requests", "message": "Too many requests",
                                         "details": {"retry_after": retry}}}).encode()
            await send({"type": "http.response.start", "status": 429,
                        "headers": [(b"content-type", b"application/json"), (b"retry-after", str(retry).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        q.append(now)
        if now - self.swept > 300:  # forget quiet addresses
            self.swept = now
            for k in [k for k, v in self.hits.items() if not v or now - v[-1] > 60]:
                del self.hits[k]
        await self.app(scope, receive, send)


# Paths any website may call from the browser (a lead form on the company's own site, Tilda...).
PUBLIC_CORS_PREFIXES = ("/api/v1/integrations/webform/",)
PUBLIC_CORS = [
    (b"access-control-allow-origin", b"*"),
    (b"access-control-allow-methods", b"POST, OPTIONS"),
    (b"access-control-allow-headers", b"Content-Type"),
    (b"access-control-max-age", b"86400"),
]


class PublicCORS:
    """Open CORS (no cookies, no credentials) for the public form endpoints only; everything else keeps
    the strict per-origin rules of CORSMiddleware, which sits inside this one."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(PUBLIC_CORS_PREFIXES):
            return await self.app(scope, receive, send)
        if scope["method"] == "OPTIONS":
            await send({"type": "http.response.start", "status": 204, "headers": PUBLIC_CORS})
            await send({"type": "http.response.body", "body": b""})
            return

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [h for h in message.get("headers", []) if not h[0].lower().startswith(b"access-control-")]
                message["headers"] = headers + PUBLIC_CORS
            await send(message)

        await self.app(scope, receive, wrapped)
