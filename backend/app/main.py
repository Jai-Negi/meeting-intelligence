import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_email import router as email_router
from app.api.routes_history import router as history_router
from app.api.routes_meetings import router as meetings_router
from app.config import get_settings
from app.database.maintenance import fail_interrupted_jobs
from app.database.session import init_db
from app.logging_config import setup_logging
from app.request_context import REQUEST_ID_HEADER, RequestIdMiddleware
from app.tracing import setup_tracing, shutdown_tracing
from app.upload_limit import UploadSizeLimitMiddleware

settings = get_settings()
setup_logging(
    level=settings.log_level,
    module_levels=settings.log_levels,
    log_file=settings.log_file,
    max_bytes=settings.log_file_max_bytes,
    backup_count=settings.log_file_backup_count,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_tracing(
        enabled=settings.tracing_enabled,
        endpoint=settings.otlp_traces_endpoint,
        service_name=settings.tracing_service_name,
        export_timeout_seconds=settings.otlp_export_timeout_seconds,
    )
    init_db()
    fail_interrupted_jobs()
    logger.info(
        "application starting",
        extra={"environment": settings.environment, "llm_providers": settings.llm_provider_chain},
    )
    yield
    shutdown_tracing()


app = FastAPI(
    title=settings.app_name,
    description="Multi agent meeting intelligence engine",
    version="0.1.0",
    lifespan=lifespan,
)

# Added first so it sits inside CORS: the browser can then read its error
app.add_middleware(UploadSizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lets the frontend read the request id, so a user can quote it in a bug report
    expose_headers=[REQUEST_ID_HEADER],
)
# Added last so it wraps everything else, including CORS
app.add_middleware(RequestIdMiddleware)

app.include_router(meetings_router)
app.include_router(history_router)
app.include_router(email_router)


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "environment": settings.environment,
        "transcription_provider": settings.transcription_provider,
        # The upload limit in MB, so the frontend can refuse a larger file before sending it
        "max_upload_mb": settings.effective_max_upload_mb,
    }
