from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from slowapi.errors import RateLimitExceeded

from app.api.v1.analytics import router as analytics_router
from app.api.v1.auth import router as auth_router
from app.api.v1.documents import router as documents_router
from app.api.v1.planner import router as planner_router
from app.api.v1.profiles import router as profiles_router
from app.api.v1.progress import router as progress_router
from app.api.v1.revisions import router as revisions_router
from app.api.v1.search import router as search_router
from app.api.v1.syllabus import router as syllabus_router
from app.api.v1.topics import router as topics_router
from app.core.config import settings
from app.core.rate_limit import limiter, rate_limit_exceeded_handler
from app.document_processing.worker import document_worker


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await document_worker.start()
    try:
        yield
    finally:
        await document_worker.stop()


app = FastAPI(
    title="SyllabusFlow API",
    version="0.1.0",
    description="SyllabusFlow Backend API",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """Liveness health check endpoint."""
    return {"status": "ok"}


app.include_router(auth_router, prefix="/api/v1")
app.include_router(profiles_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(syllabus_router, prefix="/api/v1")
app.include_router(topics_router, prefix="/api/v1")
app.include_router(progress_router, prefix="/api/v1")
app.include_router(search_router, prefix="/api/v1")
app.include_router(planner_router, prefix="/api/v1")
app.include_router(revisions_router, prefix="/api/v1")
app.include_router(analytics_router, prefix="/api/v1")
