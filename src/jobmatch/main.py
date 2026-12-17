"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request

from jobmatch.config import settings
from jobmatch.database import init_db
from jobmatch.security import SecurityMiddleware, validate_security_settings
from jobmatch.services.automation_scheduler import create_automation_scheduler
from jobmatch.web.routes import router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize local storage and database on startup."""
    validate_security_settings(settings)
    Path("data").mkdir(parents=True, exist_ok=True)
    init_db()
    scheduler = create_automation_scheduler()
    scheduler.start()
    app.state.automation_scheduler = scheduler
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="JobMatch",
    description="Busca e compatibilidade de vagas com processamento local de perfil.",
    version="0.1.0",
    lifespan=lifespan,
)

project_root = Path(__file__).resolve().parents[2]
app.mount("/static", StaticFiles(directory=str(project_root / "static")), name="static")
app.include_router(router)

app.add_middleware(SecurityMiddleware, settings=settings)


@app.get("/health", response_class=JSONResponse)
def health() -> dict[str, str]:
    """Simple health check for local development and automated tests."""
    return {"status": "ok", "application": "JobMatch"}


@app.exception_handler(404)
async def not_found_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": "Recurso não encontrado."})
