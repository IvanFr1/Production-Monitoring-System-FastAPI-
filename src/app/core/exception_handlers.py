from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import (
    DBAPIError,
    IntegrityError,
    SQLAlchemyError,
)
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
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


# ---------- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ----------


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


def _get_sqlstate(exc: SQLAlchemyError) -> str | None:
    """Извлекает код ошибки PostgreSQL из исключения SQLAlchemy."""

    if not isinstance(exc, DBAPIError):
        return None

    original_error = exc.orig

    return (
        getattr(original_error, "sqlstate", None)
        or getattr(original_error, "pgcode", None)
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


# ---------- ОШИБКИ БАЗЫ ДАННЫХ ----------


async def sqlalchemy_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Обрабатывает исключения SQLAlchemy."""

    if not isinstance(exc, SQLAlchemyError):
        raise exc

    request_id = getattr(request.state, "request_id", None)
    sqlstate = _get_sqlstate(exc)

    status_code = 500
    error_code = "database_error"
    message = "Внутренняя ошибка базы данных"

    # Нарушение уникальности
    if isinstance(exc, IntegrityError) and sqlstate == "23505":
        status_code = 409
        error_code = "unique_violation"
        message = "Запись с такими данными уже существует"

    # Нарушение внешнего ключа
    elif isinstance(exc, IntegrityError) and sqlstate == "23503":
        status_code = 409
        error_code = "foreign_key_violation"
        message = "Операция невозможна из-за связанных данных"

    # Таймаут получения подключения
    elif isinstance(exc, SQLAlchemyTimeoutError):
        status_code = 503
        error_code = "database_timeout"
        message = "Превышено время ожидания подключения к базе данных"

    # Потеря соединения с PostgreSQL
    elif isinstance(exc, DBAPIError) and (
        exc.connection_invalidated
        or (sqlstate is not None and sqlstate.startswith("08"))
    ):
        status_code = 503
        error_code = "database_unavailable"
        message = "База данных временно недоступна"

    # Диагностическая информация
    log_data = {
        "error_code": error_code,
        "exception_type": type(exc).__name__,
        "sqlstate": sqlstate,
        "status_code": status_code,
        "request_id": request_id,
        "path": request.url.path,
    }

    if status_code >= 500:
        logger.error(
            "database_exception",
            **log_data,
        )
    else:
        logger.warning(
            "database_exception",
            **log_data,
        )

    return _build_error_response(
        request=request,
        status_code=status_code,
        error_code=error_code,
        message=message,
    )


# ---------- НЕПРЕДВИДЕННЫЕ ИСКЛЮЧЕНИЯ ----------


async def unhandled_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Обрабатывает непредвиденные исключения приложения."""

    request_id = getattr(request.state, "request_id", None)

    response = _build_error_response(
        request=request,
        status_code=500,
        error_code="internal_server_error",
        message="Внутренняя ошибка сервера",
    )

    if request_id is not None:
        response.headers["X-Request-ID"] = request_id

    return response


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

    app.add_exception_handler(
        SQLAlchemyError,
        sqlalchemy_exception_handler,
    )

    app.add_exception_handler(
        Exception,
        unhandled_exception_handler,
    )
