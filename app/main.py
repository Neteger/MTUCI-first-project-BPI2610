from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.errors import Conflict, NotFound, ScheduleError
from app.routers.api import router as api_router
from app.routers.web import router as web_router
from app.routers.web import templates

ROOT = Path(__file__).resolve().parent


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Расписание БПИ2610")
    app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, same_site="lax")
    app.include_router(api_router)
    app.include_router(web_router)
    app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")

    @app.exception_handler(NotFound)
    async def missing(request: Request, exc: NotFound) -> JSONResponse:
        if request.url.path.startswith("/api"):
            return JSONResponse(status_code=404, content={"detail": str(exc)})
        return templates.TemplateResponse(
            request,
            "error.html",
            {"user": None, "message": str(exc)},
            status_code=404,
        )

    @app.exception_handler(Conflict)
    async def conflict(_request: Request, exc: Conflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ScheduleError)
    async def rejected(_request: Request, exc: ScheduleError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    return app


app = create_app()
