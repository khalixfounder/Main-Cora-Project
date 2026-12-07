import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models  # noqa: F401  (register all tables)
from app.core import scheduler
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.middleware import RateLimit, SecurityHeaders
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import auth_router, roles_router, teams_router, users_router
from app.modules.auth.security_router import router as security_router
from app.modules.chats.router import router as chats_router
from app.modules.crm.router import leads_router, pipelines_router, tasks_router
from app.modules.customers.router import customers_router, payments_router, tariffs_router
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
        allow_headers=["Authorization", "Content-Type", "X-Cora-Signature"],
        expose_headers=["Content-Disposition", "Retry-After"],
    )
    app.add_middleware(SecurityHeaders)
    install_error_handlers(app)

    api = APIRouter(prefix="/api/v1")
    for r in (
        auth_router, users_router, teams_router, roles_router, audit_router, settings_router,
        notifications_router, pipelines_router, leads_router, tasks_router, customers_router,
        payments_router, tariffs_router, reports_router, search_router, export_router, integrations_router,
        support_router, chats_router, channels_router, security_router,
    ):
        api.include_router(r)
    app.include_router(api)

    @app.get("/health", tags=["system"])
    async def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
