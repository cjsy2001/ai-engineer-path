"""The FastAPI application: `create_app()`, the routes and the dependency hooks.

The routes never call the SDK. They depend on `get_settings` and `get_model_client`, which
tests replace through `app.dependency_overrides`, so the suite runs with no network and no key.
"""

from typing import Annotated, Literal

from fastapi import Depends, FastAPI
from pydantic import BaseModel, ConfigDict

from foundations import __version__
from foundations.config import Settings
from foundations.llm.base import ModelClient


class Health(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    version: str


def get_settings() -> Settings:
    """Settings from the process environment. Loads with no credential."""
    return Settings()


def get_model_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ModelClient | None:
    """The model client the extraction route calls, or None when no credential is set.

    The health route does not depend on this. The real client is wired in with the
    extraction route.
    """
    return None


def create_app() -> FastAPI:
    app = FastAPI(
        title="Foundations service",
        version=__version__,
        description="Local service that extracts structured fields from a security advisory.",
    )

    @app.get("/healthz", summary="Health check. Calls no model.")
    def healthz() -> Health:
        return Health(status="ok", version=__version__)

    return app
