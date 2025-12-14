# Production_monitoring/middlewares/auth_middleware.py
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi.responses import RedirectResponse


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):

        # значения по умолчанию
        request.state.user = None
        request.state.role = "guest"

        # публичные маршруты
        if (
            request.url.path.startswith("/users/login")
            or request.url.path.startswith("/static")
        ):
            return await call_next(request)

        # проверка сессии
        user = request.session.get("user")
        if user:
            request.state.user = user["username"]
            request.state.role = user["role"]
            return await call_next(request)

        # ❌ не авторизован
        return RedirectResponse("/users/login/", status_code=303)
