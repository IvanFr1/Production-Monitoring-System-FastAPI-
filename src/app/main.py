import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware import Middleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.core.config import get_settings
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import (
    configure_logging,
    get_logging_stats,
    shutdown_logging,
)
from app.database import engine
from app.middlewares.auth_middleware import AuthMiddleware
from app.middlewares.logging_middleware import LoggingMiddleware
from app.views import (
    dashboard_views,
    debug_views,
    imm_views,
    loader_views,
    mould_views,
    users_view,
)

# ---------- КОНФИГУРАЦИЯ ----------


settings = get_settings()

logger = structlog.get_logger(__name__)

BASE_DIR = Path(__file__).resolve().parent

templates = Jinja2Templates(
    directory=BASE_DIR / "templates",
)


# ---------- MIDDLEWARE ----------


middleware = [
    Middleware(
        SessionMiddleware,
        secret_key=settings.auth.secret_key.get_secret_value(),
    ),
    Middleware(LoggingMiddleware),
    Middleware(AuthMiddleware),
]


# ---------- ЖИЗНЕННЫЙ ЦИКЛ ПРИЛОЖЕНИЯ ----------


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Управляет запуском и завершением приложения."""

    configure_logging()

    try:
        logger.info(
            "application_started",
            app_name=app.title,
            debug=app.debug,
            monitoring_enabled=settings.monitoring_enabled,
        )

        async with asyncio.TaskGroup() as task_group:
            monitoring_task: asyncio.Task[None] | None = None

            if settings.monitoring_enabled:
                monitoring_task = task_group.create_task(
                    dashboard_views.poll_all_imms_forever(),
                    name="imm_monitoring_manager",
                )

                logger.info(
                    "monitoring_task_created",
                    poll_interval=settings.tpa_poll_interval,
                )

            else:
                logger.info("monitoring_disabled")

            try:
                yield

            finally:
                logger.info("application_stopping")

                if monitoring_task is not None:
                    monitoring_task.cancel()

                    logger.info("monitoring_cancellation_requested")

    except Exception:
        logger.exception("application_lifespan_error")
        raise

    finally:
        try:
            await engine.dispose()

            logger.info("database_engine_disposed")

            logger.info(
                "application_stopped",
                logging_stats=get_logging_stats(),
            )

        except Exception:
            logger.exception("application_shutdown_error")
            raise

        finally:
            await asyncio.to_thread(shutdown_logging)


# ---------- СОЗДАНИЕ ПРИЛОЖЕНИЯ ----------


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    middleware=middleware,
    lifespan=lifespan,
)


# ---------- ОБРАБОТЧИКИ ИСКЛЮЧЕНИЙ ----------


register_exception_handlers(app)

# ---------- СТАТИЧЕСКИЕ ФАЙЛЫ ----------


app.mount(
    "/static",
    StaticFiles(directory=BASE_DIR / "static"),
    name="static",
)


# ---------- РЕГИСТРАЦИЯ РОУТЕРОВ ----------


app.include_router(imm_views.router)
app.include_router(mould_views.router)
app.include_router(loader_views.router)
app.include_router(users_view.router)
app.include_router(dashboard_views.router)
app.include_router(debug_views.router)


# ---------- ГЛАВНАЯ СТРАНИЦА ----------


@app.get("/")
def home(request: Request):
    """Отображает главную страницу приложения."""

    return templates.TemplateResponse(
        request=request,
        name="home.html",
    )
