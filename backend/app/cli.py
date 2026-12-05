"""Command line: python -m app.cli <command>

  bootstrap         seed permissions, default roles and pipeline, superadmin from env
  create-superadmin <full name> <email-or-phone> <password>
  billing           run the overdue / reminder job once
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
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
