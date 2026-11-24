"""FastAPI application entry point."""

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from autonoetic import __version__
from autonoetic.api.errors import install_error_handlers
from autonoetic.config import get_settings


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str


v1 = APIRouter(prefix="/api/v1")


@v1.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__, environment=get_settings().environment)


def create_app() -> FastAPI:
    application = FastAPI(title="Autonoetic API", version=__version__)
    application.include_router(v1)
    install_error_handlers(application)
    return application


app = create_app()
