import asyncio
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware import Middleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.core.config import get_settings
from app.middlewares.auth_middleware import AuthMiddleware
from app.views import (
    dashboard_views,
    debug_views,
    imm_views,
    loader_views,
    mould_views,
    users_view,
)

settings = get_settings()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

middleware = [
    Middleware(
        SessionMiddleware,
        secret_key=settings.auth.secret_key.get_secret_value(),
    ),
    Middleware(AuthMiddleware),
]

# ---------- ЖИЗНЕННЫЙ ЦИКЛ ПРИЛОЖЕНИЯ ----------
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    async with asyncio.TaskGroup() as task_group:
        monitoring_task = task_group.create_task(
            dashboard_views.poll_all_imms_forever(),
            name="imm_monitoring_manager",
        )

        try:
            yield

        finally:
            monitoring_task.cancel()

app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    middleware=middleware,
    lifespan=lifespan,
)

# ======================
# STATIC FILES
# ======================
app.mount(
    "/static",
    StaticFiles(directory=os.path.join(BASE_DIR, "static")),
    name="static",
)

# Роутеры
app.include_router(imm_views.router)
app.include_router(mould_views.router)
app.include_router(loader_views.router)
app.include_router(dashboard_views.router)
app.include_router(users_view.router)
app.include_router(debug_views.router)


@app.get("/")
def home(request: Request):
    return templates.TemplateResponse("home.html", {"request": request})

