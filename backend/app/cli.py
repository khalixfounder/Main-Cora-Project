"""Command line: python -m app.cli <command>

  bootstrap         seed permissions, default roles and pipeline, superadmin from env
  create-superadmin <full name> <email-or-phone> <password>
  billing           run the overdue / reminder job once
  twofa-off         break-glass: switch the company Telegram-code policy off (server access only)
  unlink-telegram <email-or-phone>   break-glass: forget a user's Telegram so they can link a new one
"""

import asyncio
import sys

from app import models  # noqa: F401
from app.core.db import SessionLocal
from app.core.security import hash_password


async def _bootstrap() -> None:
    from app.bootstrap import bootstrap

    async with SessionLocal() as session:
        print(await bootstrap(session))


async def _create_superadmin(full_name: str, login: str, password: str) -> None:
    from app.modules.auth.models import User

    async with SessionLocal() as session:
        email, phone = (login, None) if "@" in login else (None, login)
        session.add(User(full_name=full_name, email=email, phone=phone,
                         password_hash=hash_password(password), is_superadmin=True))
        await session.commit()
        print(f"superadmin created: {login}")


async def _billing() -> None:
    from app.core.scheduler import run_once

    print(await run_once())


async def _twofa_off() -> None:
    from app.modules.audit.service import record
    from app.modules.settings.models import SystemSetting

    async with SessionLocal() as session:
        row = await session.get(SystemSetting, "twofa_mode")
        if row is None:
            session.add(SystemSetting(key="twofa_mode", value="off"))
        else:
            row.value = "off"
        record(session, actor_id=None, action="setting.update", entity_type="system_settings", entity_id="twofa_mode",
               after={"value": "off"}, meta={"via": "cli", "break_glass": True})
        await session.commit()
        print("twofa_mode = off")


async def _unlink_telegram(login: str) -> None:
    from sqlalchemy import func, or_, select

    from app.modules.audit.service import record
    from app.modules.auth import security as sec
    from app.modules.auth.models import User

    async with SessionLocal() as session:
        user = await session.scalar(select(User).where(or_(func.lower(User.email) == login.lower(), User.phone == login)))
        if user is None:
            print("user not found")
            return
        user.tg_id = None
        await sec.end_sessions(session, user.id, by=None, reason="telegram_changed")
        record(session, actor_id=None, action="user.update", entity=user, after={"tg_id": None},
               meta={"via": "cli", "break_glass": True})
        await session.commit()
        print(f"telegram unlinked: {login}")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    cmd, args = argv[0], argv[1:]
    if cmd == "bootstrap":
        asyncio.run(_bootstrap())
    elif cmd == "create-superadmin" and len(args) == 3:
        asyncio.run(_create_superadmin(*args))
    elif cmd == "billing":
        asyncio.run(_billing())
    elif cmd == "twofa-off":
        asyncio.run(_twofa_off())
    elif cmd == "unlink-telegram" and len(args) == 1:
        asyncio.run(_unlink_telegram(args[0]))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
