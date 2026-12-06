"""Encrypts integration keys at rest (amoCRM token, Meta app secret...).

Stdlib only: a keystream from HMAC-SHA256 in counter mode, then an HMAC tag over
nonce + ciphertext (encrypt-then-MAC). Keys come from JWT_SECRET, so rotating
JWT_SECRET means re-entering the integration keys.
"""

import base64
import hashlib
import hmac
import json
import os

from app.core.config import get_settings


class SecretBoxError(ValueError):
    pass


def _keys() -> tuple[bytes, bytes]:
    root = hashlib.sha256(("cora-secretbox|" + get_settings().jwt_secret).encode()).digest()
    return hmac.new(root, b"enc", hashlib.sha256).digest(), hmac.new(root, b"mac", hashlib.sha256).digest()


def _stream(key: bytes, nonce: bytes, n: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < n:
        out += hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        counter += 1
    return bytes(out[:n])


def seal(data: dict) -> str:
    enc, mac = _keys()
    plain = json.dumps(data, separators=(",", ":")).encode()
    nonce = os.urandom(16)
    ct = bytes(a ^ b for a, b in zip(plain, _stream(enc, nonce, len(plain))))
    tag = hmac.new(mac, nonce + ct, hashlib.sha256).digest()
    return "v1." + base64.urlsafe_b64encode(nonce + tag + ct).decode()


def open_box(token: str | None) -> dict:
    if not token:
        return {}
    if not token.startswith("v1."):
        raise SecretBoxError("unknown format")
    raw = base64.urlsafe_b64decode(token[3:].encode())
    nonce, tag, ct = raw[:16], raw[16:48], raw[48:]
    enc, mac = _keys()
    if not hmac.compare_digest(tag, hmac.new(mac, nonce + ct, hashlib.sha256).digest()):
        raise SecretBoxError("integrity check failed")
    return json.loads(bytes(a ^ b for a, b in zip(ct, _stream(enc, nonce, len(ct)))))
