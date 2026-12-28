"""FastAPI app factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.config import get_settings
from app.core.body_limit import BodyLimitMiddleware
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.request_context import RequestIdMiddleware
from app.core.security_headers import CsrfHeaderMiddleware, SecurityHeadersMiddleware
from app.db.session import UnitOfWorkMiddleware
from app.modules.activity.router import router as activity_router
from app.modules.analytics.router import router as analytics_router
from app.modules.archive.router import router as archive_router
from app.modules.assist.router import router as assist_router
from app.modules.auth.router import router as auth_router
from app.modules.career.router import router as career_router
from app.modules.connections.router import router as insights_router
from app.modules.contacts.router import router as contacts_router
from app.modules.content.router import router as content_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.enrichment.router import router as enrichment_router
from app.modules.events.router import router as events_router
from app.modules.extension.router import router as extension_router
from app.modules.founders.router import router as founders_router
from app.modules.jobs.router import router as jobs_router
from app.modules.linkedin.router import router as linkedin_router
from app.modules.outreach.router import router as outreach_router
from app.modules.people.router import router as people_router
from app.modules.priorities.router import router as priorities_router
from app.modules.rules.router import router as rules_router
from app.modules.search.router import router as search_router
from app.modules.uploads.router import router as uploads_router


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="ConnectIQ API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json"
    )
    # Middleware added first sits innermost. Order, outermost first:
    # security headers -> request id -> CSRF header check -> body limit -> unit of work -> routes
    app.add_middleware(UnitOfWorkMiddleware)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(CsrfHeaderMiddleware)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    origins = get_settings().cors_origins
    if "*" in origins:
        raise RuntimeError("CORS_ORIGINS must name exact addresses: with cookies, * would let any site in.")
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-Requested-With", "Last-Event-ID"],
        )
    install_error_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(uploads_router)
    app.include_router(jobs_router)
    app.include_router(insights_router)
    app.include_router(rules_router)
    app.include_router(people_router)
    app.include_router(contacts_router)
    app.include_router(enrichment_router)
    app.include_router(dashboard_router)
    app.include_router(archive_router)
    app.include_router(priorities_router)
    app.include_router(outreach_router)
    app.include_router(founders_router)
    app.include_router(career_router)
    app.include_router(analytics_router)
    app.include_router(activity_router)
    app.include_router(content_router)
    app.include_router(linkedin_router)
    app.include_router(events_router)
    app.include_router(extension_router)
    app.include_router(search_router)
    app.include_router(assist_router)
    return app


app = create_app()
