from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import AppError

logger = structlog.get_logger(__name__)


# ---------- СТАНДАРТНЫЕ HTTP-ОШИБКИ ----------


HTTP_ERRORS: dict[int, tuple[str, str]] = {
    400: ("bad_request", "Некорректный запрос"),
    401: ("unauthorized", "Необходима авторизация"),
    403: ("forbidden", "Недостаточно прав"),
    404: ("not_found", "Запрашиваемый ресурс не найден"),
    405: ("method_not_allowed", "Метод запроса не поддерживается"),
    409: ("conflict", "Конфликт данных"),
    422: ("validation_error", "Ошибка валидации данных"),
    429: ("too_many_requests", "Превышено количество запросов"),
    500: ("internal_server_error", "Внутренняя ошибка сервера"),
    503: ("service_unavailable", "Сервис временно недоступен"),
}


# ---------- ФОРМИРОВАНИЕ ОТВЕТА ----------


def _build_error_response(
    request: Request,
    status_code: int,
    error_code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
) -> JSONResponse:
    """Формирует единый JSON-ответ при возникновении ошибки."""

    request_id = getattr(request.state, "request_id", None)

    error: dict[str, Any] = {
        "code": error_code,
        "message": message,
        "request_id": request_id,
    }

    if details is not None:
        error["details"] = details

    return JSONResponse(
        status_code=status_code,
        content={"error": error},
    )


# ---------- ИСКЛЮЧЕНИЯ ПРИЛОЖЕНИЯ ----------


async def app_error_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Обрабатывает собственные исключения приложения."""

    if not isinstance(exc, AppError):
        raise exc

    if exc.status_code >= 500:
        logger.error(
            "application_error",
            error_code=exc.error_code,
            status_code=exc.status_code,
            path=request.url.path,
            request_id=getattr(request.state, "request_id", None),
            exc_info=exc,
        )

    return _build_error_response(
        request=request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        message=exc.message,
    )


# ---------- HTTP-ИСКЛЮЧЕНИЯ ----------


async def http_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Обрабатывает стандартные HTTP-исключения."""

    if not isinstance(exc, StarletteHTTPException):
        raise exc

    error_code, message = HTTP_ERRORS.get(
        exc.status_code,
        ("http_error", "Ошибка HTTP-запроса"),
    )

    response = _build_error_response(
        request=request,
        status_code=exc.status_code,
        error_code=error_code,
        message=message,
    )

    if exc.headers:
        response.headers.update(exc.headers)

    return response


# ---------- ОШИБКИ ВАЛИДАЦИИ ----------


async def validation_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Обрабатывает ошибки валидации входящих данных."""

    if not isinstance(exc, RequestValidationError):
        raise exc

    errors = [
        {
            "field": ".".join(str(item) for item in error["loc"]),
            "type": error["type"],
        }
        for error in exc.errors()
    ]

    return _build_error_response(
        request=request,
        status_code=422,
        error_code="validation_error",
        message="Некорректные входные данные",
        details=errors,
    )


# ---------- РЕГИСТРАЦИЯ ОБРАБОТЧИКОВ ----------


def register_exception_handlers(app: FastAPI) -> None:
    """Регистрирует обработчики исключений FastAPI."""

    app.add_exception_handler(
        AppError,
        app_error_handler,
    )

    app.add_exception_handler(
        StarletteHTTPException,
        http_exception_handler,
    )

    app.add_exception_handler(
        RequestValidationError,
        validation_exception_handler,
    )
