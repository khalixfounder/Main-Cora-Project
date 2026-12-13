import asyncio
import contextlib
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app import models  # noqa: F401  (register all tables)
from app.core import scheduler
from app.core.config import get_settings
from app.core.errors import NotFound, install_error_handlers
from app.core.middleware import PublicCORS, RateLimit, SecurityHeaders
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import auth_router, roles_router, teams_router, users_router
from app.modules.auth.security_router import router as security_router
from app.modules.chats.router import router as chats_router
from app.modules.chats.staff import router as staff_chats_router
from app.modules.chats.avatars import router as avatars_router
from app.modules.expenses.router import router as expenses_router
from app.modules.hr.router import router as hr_router
from app.modules.accounts.router import router as accounts_router
from app.modules.paylinks.router import router as paylinks_router
from app.modules.paylinks.merchant import router as merchant_router
from app.modules.crm.router import leads_router, pipelines_router, tasks_router
from app.modules.customers.router import customers_router, payments_router, tariffs_router
from app.modules.approvals.router import router as approvals_router
from app.modules.export.router import router as export_router
from app.modules.integrations.channels_router import router as channels_router
from app.modules.integrations.router import router as integrations_router
from app.modules.notifications.router import router as notifications_router
from app.modules.reports.router import router as reports_router
from app.modules.search.router import router as search_router
from app.modules.settings.router import router as settings_router
from app.modules.support.router import router as support_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    stop = asyncio.Event()
    task = asyncio.create_task(scheduler.loop(stop)) if settings.scheduler_enabled else None
    yield
    stop.set()
    if task:
        with contextlib.suppress(asyncio.CancelledError):
            await task


def create_app() -> FastAPI:
    settings = get_settings()
    prod = settings.environment in ("prod", "production")
    # No interactive API docs in production: they map every endpoint for an attacker.
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan,
                  docs_url=None if prod else "/docs", redoc_url=None, openapi_url=None if prod else "/openapi.json")
    app.add_middleware(RateLimit, per_minute=settings.rate_limit_per_minute)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Cora-Signature", "X-Confirm-Password"],
        expose_headers=["Content-Disposition", "Retry-After"],
    )
    app.add_middleware(PublicCORS)
    app.add_middleware(SecurityHeaders)
    install_error_handlers(app)

    api = APIRouter(prefix="/api/v1")
    for r in (
        auth_router, users_router, teams_router, roles_router, audit_router, settings_router,
        notifications_router, pipelines_router, leads_router, tasks_router, customers_router,
        payments_router, tariffs_router, reports_router, search_router, export_router, integrations_router,
        support_router, staff_chats_router, chats_router, avatars_router, expenses_router, hr_router, accounts_router, paylinks_router, merchant_router, channels_router, security_router,
        approvals_router,
    ):
        api.include_router(r)
    app.include_router(api)

    @app.get("/health", tags=["system"])
    async def health() -> dict:
        return {"status": "ok"}

    if settings.static_dir and Path(settings.static_dir, "index.html").is_file():
        _serve_web(app, Path(settings.static_dir))

    return app


def _serve_web(app: FastAPI, root: Path) -> None:
    """The built web app from the same address as the API (one cloud service). Unknown paths get index.html,
    so the app's own routes (/leads/3, /security...) open directly; /api/* never falls through to it."""
    root = root.resolve()
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    async def web(path: str):
        if path.startswith("api/"):
            raise NotFound()
        file = (root / path).resolve()
        if path and file.is_file() and file.is_relative_to(root):
            # hashed build files never change: cache them for a year; everything else is checked each time
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


app = create_app()
