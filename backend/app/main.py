"""Lala — бронирование посуточной аренды для lalafo. API и раздача интерфейса.

Запуск: uvicorn app.main:app --reload  (из папки backend)
Интерфейс: http://localhost:8000/        Документация API: http://localhost:8000/docs
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import SessionLocal
from .routers import admin, assistant, guest, host, public
from .security import limit_writes, require_csrf_header
from .services.assistant import install_hooks
from .services.bookings import BookingError, auto_close, expire_pending
from .timeutil import utcnow

log = logging.getLogger("lala")


def run_migrations() -> None:
    from alembic.config import Config

    from alembic import command

    from .config import BASE_DIR
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(cfg, "head")


async def expiry_loop() -> None:
    """Раз в минуту освобождаем даты просроченных заявок, даже если никто не заходил."""
    while True:
        await asyncio.sleep(settings.expire_every_seconds)
        try:
            with SessionLocal() as db:
                now = utcnow()
                if expire_pending(db, now) + auto_close(db, now):
                    db.commit()
        except Exception:  # фоновая задача не должна падать
            log.exception("expiry loop failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.auto_migrate:
        run_migrations()
    if settings.seed_demo:
        from .seed import seed_if_empty, wipe
        with SessionLocal() as db:
            if settings.reset_demo_on_start:
                wipe(db)
                log.info("demo data reset on start")
            seed_if_empty(db)
    from .services.assistant import load_learned
    with SessionLocal() as db:
        load_learned(db)  # Lala AI: дообучиться на фразах, размеченных в пульте
    task = asyncio.create_task(expiry_loop())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


install_hooks()  # Lala AI: следит за датами при любом изменении броней

app = FastAPI(title="Lala — бронирование посуточной аренды", version="2.0.0", lifespan=lifespan,
              dependencies=[Depends(require_csrf_header), Depends(limit_writes)],
              docs_url="/docs", redoc_url=None)

if settings.allowed_origins:
    app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["Content-Type", "X-Requested-With"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    elif "Cache-Control" not in response.headers:
        # Интерфейс: браузер каждый раз сверяет версию (ETag), поэтому после деплоя
        # сразу видно новое, а неизменённые файлы приходят как 304 без повторной загрузки.
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(BookingError)
async def booking_error(_: Request, exc: BookingError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.message, **exc.extra})


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    fields = {".".join(str(x) for x in e["loc"][1:]): e["msg"] for e in exc.errors()}
    return JSONResponse(status_code=422, content={"detail": "Проверьте заполненные поля", "fields": fields})


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Что-то пошло не так. Попробуйте ещё раз"})


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


app.include_router(public.router)
app.include_router(guest.router)
app.include_router(host.router)
app.include_router(admin.router)
app.include_router(assistant.router)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"], include_in_schema=False)
def api_not_found(path: str):
    raise HTTPException(404, "Такого адреса API нет")


# Интерфейс отдаёт тот же сервер — один адрес, одна cookie, без CORS.
if settings.frontend_dir.exists():
    app.mount("/assets", StaticFiles(directory=settings.frontend_dir), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(settings.frontend_dir / "index.html")
