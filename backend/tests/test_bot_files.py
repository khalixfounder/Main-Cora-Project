"""Photos, voice messages, files and locations between staff in the Hub and the customer in the bot."""
import base64
import hashlib
import hmac
import io
import json
import math
import struct
import time
import uuid
import wave

import pytest

from app.core.config import get_settings
from tests.test_bot_commands import pull
from tests.test_bot_integration import SECRET, send
from tests.test_bot_support import support_payload

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@pytest.fixture(autouse=True)
def files_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "files_dir", str(tmp_path))
    return tmp_path


def wav(seconds=0.5) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 8))) for i in range(int(16000 * seconds))))
    return buf.getvalue()


async def bot_post(client, path, data):
    body = json.dumps({**data, "ts": time.time()}).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return await client.post(f"/integrations/bot/{path}", content=body,
                             headers={"Content-Type": "application/json", "X-Cora-Signature": sig})


async def test_staff_photo_reaches_the_bot_and_shows_in_the_chat(client, admin):
    _, headers = admin
    tid = (await send(client, support_payload(conv=500))).json()["ticket_id"]
    r = await client.post(f"/support/{tid}/files", headers=headers,
                          files={"file": ("chek.png", PNG, "image/png")}, data={"caption": "Mana chek"})
    assert r.status_code == 202, r.text

    cmd = (await pull(client))[0]
    media = cmd["payload"]["media"]
    assert cmd["action"] == "send" and media["kind"] == "photo" and cmd["payload"]["text"] == "Mana chek"

    # the bot downloads it to send it on
    got = await bot_post(client, "files/pull", {"key": media["key"]})
    assert got.status_code == 200 and got.content == PNG

    # the bot reports the line it wrote; the chat shows the photo with it
    msg = {"role": "assistant", "text": "[manager] [photo] Mana chek", "ts": 1700000100.0, "file": media["key"]}
    await send(client, {"event": "lead.message", "conversation_id": 500, "idempotency_key": "m500", "message": msg})
    lines = (await client.get(f"/support/{tid}/messages", headers=headers)).json()
    last = lines[-1]
    assert last["file"]["kind"] == "photo" and last["file"]["mime"] == "image/png"
    img = await client.get(last["file"]["url"].removeprefix("/api/v1"))
    assert img.status_code == 200 and img.content == PNG
    bad = last["file"]["url"].removeprefix("/api/v1").replace("sig=", "sig=0")
    assert (await client.get(bad)).status_code == 401


async def test_voice_recording_becomes_ogg_opus(client, admin):
    _, headers = admin
    tid = (await send(client, support_payload(conv=501))).json()["ticket_id"]
    r = await client.post(f"/support/{tid}/files", headers=headers,
                          files={"file": ("rec.wav", wav(), "audio/wav")}, data={"kind": "voice"})
    assert r.status_code == 202, r.text
    media = (await pull(client))[0]["payload"]["media"]
    assert media["kind"] == "voice" and media["mime"] == "audio/ogg"
    got = await bot_post(client, "files/pull", {"key": media["key"]})
    assert got.content[:4] == b"OggS" and b"OpusHead" in got.content[:200]

    r = await client.post(f"/support/{tid}/files", headers=headers,
                          files={"file": ("rec.webm", b"not audio", "audio/webm")}, data={"kind": "voice"})
    assert r.status_code == 400


async def test_location_and_customer_media(client, admin):
    _, headers = admin
    tid = (await send(client, support_payload(conv=502))).json()["ticket_id"]
    r = await client.post(f"/support/{tid}/send", json={"location": {"lat": 38.5598, "lng": 68.787}}, headers=headers)
    assert r.status_code == 202, r.text
    cmd = (await pull(client))[0]
    assert cmd["payload"]["location"] == {"lat": 38.5598, "lng": 68.787} and cmd["payload"]["text"] == ""
    assert (await client.post(f"/support/{tid}/send", json={}, headers=headers)).status_code == 422

    # the customer sends a photo in the bot: it is uploaded, then named in the chat line
    key = uuid.uuid4().hex
    r = await bot_post(client, "files", {"key": key, "conversation_id": "502", "kind": "photo", "mime": "image/jpeg",
                                         "name": None, "data": base64.b64encode(PNG).decode()})
    assert r.status_code == 200, r.text
    # the plain line arrived first in a transcript, the one with the file later: one line, with the photo
    line = {"role": "user", "text": "[photo] singan printer", "ts": 1700000200.0}
    await send(client, support_payload(conv=502, event="lead.message", key="t502", transcript=[line]))
    await send(client, {"event": "lead.message", "conversation_id": 502, "idempotency_key": "m502",
                        "message": {**line, "file": key}})
    lines = [m for m in (await client.get(f"/support/{tid}/messages", headers=headers)).json() if "singan" in m["text"]]
    assert len(lines) == 1 and lines[0]["file"]["kind"] == "photo"
