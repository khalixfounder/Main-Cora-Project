"""Minimal in-process job loop for F1.

Runs the billing job (overdue marking, payment reminders) every minute.
A Postgres advisory lock makes sure only one worker runs it at a time, so
several uvicorn workers are safe. F2 replaces this with Celery beat and the
SLA engine, keeping the same job functions.
"""

import asyncio
import logging

from sqlalchemy import text

from app.core.config import get_settings
from app.core.db import SessionLocal

log = logging.getLogger("cora.scheduler")
LOCK_KEY = 72_001  # arbitrary, unique to this job


async def run_once() -> dict | None:
    from app.modules.customers.service import run_billing_jobs

    async with SessionLocal() as session:
        got = await session.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY})
        if not got:
            return None
        result = await run_billing_jobs(session)
        await session.commit()
        return result


async def loop(stop: asyncio.Event) -> None:
    interval = get_settings().scheduler_interval_seconds
    while not stop.is_set():
        try:
            result = await run_once()
            if result and any(result.values()):
                log.info("billing job: %s", result)
        except Exception:  # keep the loop alive; the error is logged
            log.exception("billing job failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass
