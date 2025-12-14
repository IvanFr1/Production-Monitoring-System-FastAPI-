import os
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware

from Production_monitoring.middlewares.auth_middleware import AuthMiddleware
from Production_monitoring.views import (
    imm_views, mould_views, loader_views,
    dashboard_views, users_view, debug_views
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

middleware = [
    # Сначала сессии
    Middleware(SessionMiddleware, secret_key="SUPER_SECRET_KEY"),
    # Потом наш middleware для авторизации
    Middleware(AuthMiddleware)
]

app = FastAPI(
    title='Production Overview',
    middleware=middleware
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

