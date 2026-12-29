from functools import wraps

from fastapi import HTTPException, Request


def require_roles(*allowed_roles):
    """
    Декоратор для проверки ролей.
    Применять к async роутам FastAPI.
    """

    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            request: Request = kwargs.get("request")  # type: ignore
            if not request:
                for arg in args:
                    if isinstance(arg, Request):
                        request = arg
                        break
            if not request:
                raise RuntimeError("Request object not found in route parameters")

            user_role = request.state.role
            if user_role not in allowed_roles:
                raise HTTPException(
                    status_code=403, detail="Нет прав для этого действия"
                )
            return await func(*args, **kwargs)

        return wrapper

    return decorator
