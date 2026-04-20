from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from vast.api.routes import health, jobs


def create_app() -> FastAPI:
    app = FastAPI(title="VAST", version="0.1.0")
    app.include_router(health.router)
    app.include_router(jobs.router)
    static_dir = Path(__file__).resolve().parent.parent / "static"
    if static_dir.is_dir():
        app.mount(
            "/",
            StaticFiles(directory=static_dir, html=True),
            name="static",
        )
    return app


app = create_app()


def run() -> None:
    """Entrypoint for `vast-api` script."""
    import uvicorn

    from vast.config import get_settings

    uvicorn.run(
        "vast.api.app:app", host="0.0.0.0", port=8000, reload=get_settings().debug
    )
