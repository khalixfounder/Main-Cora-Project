"""Photos, voice messages, videos and files of bot conversations.

Staff attach them in the Hub and the bot delivers them to the customer; what a
customer sends in the bot is uploaded here so the conversation shows it.
Files sit on disk (`files_dir`); the browser fetches them through short-lived
signed links, because <img>/<audio> cannot send the login header.
"""

import hashlib
import hmac
import io
import mimetypes
import re
import time
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.integrations.models import BotFile

MAX_SIZE = 20 * 1024 * 1024  # what a Telegram bot can download
KINDS = {"photo", "video", "voice", "audio", "document", "animation", "video_note"}
LINK_TTL = 6 * 3600
KEY_RE = re.compile(r"^[0-9a-f]{32}$")


class FileTooLarge(AppError):
    status_code = 413
    code = "file_too_large"


class BadFile(AppError):
    code = "bad_file"


def new_key() -> str:
    return uuid.uuid4().hex


def valid_key(key: object) -> str | None:
    return key if isinstance(key, str) and KEY_RE.match(key) else None


def kind_for(mime: str, name: str | None, wanted: str | None = None) -> str:
    """How Telegram shows it: a photo, a video, a voice message, music or a plain file."""
    if wanted in ("voice", "document"):
        return wanted
    mime = (mime or "").lower()
    if mime == "image/gif":
        return "animation"
    if mime in ("image/jpeg", "image/png", "image/webp"):
        return "photo"
    if mime.startswith("video/") and mime in ("video/mp4", "video/quicktime", "video/webm"):
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    return "document"


def guess_mime(name: str | None, mime: str | None) -> str:
    if mime and mime != "application/octet-stream":
        return mime.split(";")[0].strip().lower()
    return (mimetypes.guess_type(name or "")[0] or "application/octet-stream").lower()


def to_voice(data: bytes) -> bytes:
    """A browser recording (webm, mp4, ogg) as OGG/Opus, the only format Telegram plays as a voice message."""
    import av  # heavy; only needed here

    try:
        src = av.open(io.BytesIO(data))
        out_buf = io.BytesIO()
        dst = av.open(out_buf, mode="w", format="ogg")
        stream = dst.add_stream("libopus", rate=48000)
        stream.layout = "mono"
        resampler = av.AudioResampler(format="s16", layout="mono", rate=48000)
        for frame in src.decode(audio=0):
            for f in resampler.resample(frame):
                for packet in stream.encode(f):
                    dst.mux(packet)
        for f in resampler.resample(None):
            for packet in stream.encode(f):
                dst.mux(packet)
        for packet in stream.encode(None):
            dst.mux(packet)
        dst.close()
        src.close()
    except Exception as exc:  # noqa: BLE001 — any decoder error means the recording is unusable
        raise BadFile("This recording could not be read") from exc
    return out_buf.getvalue()


def _dir() -> Path:
    d = Path(get_settings().files_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


async def save(
    session: AsyncSession, data: bytes, *, conversation_id: str, kind: str, mime: str, name: str | None,
    direction: str, created_by_id: int | None = None, key: str | None = None,
) -> BotFile:
    if not data:
        raise BadFile("The file is empty")
    if len(data) > MAX_SIZE:
        raise FileTooLarge("The file is larger than 20 MB")
    key = key or new_key()
    existing = await session.scalar(select(BotFile).where(BotFile.key == key))
    if existing is not None:
        return existing
    path = _dir() / key
    path.write_bytes(data)
    row = BotFile(
        key=key, conversation_id=str(conversation_id)[:64], direction=direction,
        kind=kind if kind in KINDS else "document", name=(name or None) and name[:200], mime=mime[:100],
        size=len(data), path=str(path), created_by_id=created_by_id,
    )
    session.add(row)
    await session.flush()
    return row


def read(row: BotFile) -> bytes:
    return Path(row.path).read_bytes()


def _sig(key: str, exp: int) -> str:
    secret = (get_settings().jwt_secret or "").encode()
    return hmac.new(secret, f"file:{key}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def link(key: str) -> str:
    exp = int(time.time()) + LINK_TTL
    return f"/api/v1/integrations/files/{key}?exp={exp}&sig={_sig(key, exp)}"


def link_ok(key: str, exp: int, sig: str) -> bool:
    return exp >= time.time() and hmac.compare_digest(_sig(key, exp), sig or "")


def info(row: BotFile) -> dict:
    return {"url": link(row.key), "kind": row.kind, "name": row.name, "mime": row.mime, "size": row.size}


async def messages_out(session: AsyncSession, rows: list) -> list[dict]:
    """Chat lines for the browser, each with its photo/voice/file when it has one."""
    keys = {m.file_key for m in rows if m.file_key}
    found = {}
    if keys:
        found = {f.key: f for f in await session.scalars(select(BotFile).where(BotFile.key.in_(keys)))}
    return [
        {"id": m.id, "role": m.role, "text": m.text, "sent_at": m.sent_at, "author": m.author,
         "file": info(found[m.file_key]) if m.file_key in found else None}
        for m in rows
    ]
