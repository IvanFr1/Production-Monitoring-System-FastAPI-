import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.exceptions import (
    AlreadyExistsError,
    AppError,
    AuthenticationError,
    BusinessRuleError,
    NotFoundError,
    PermissionDeniedError,
)


# ---------- СОБСТВЕННЫЕ ИСКЛЮЧЕНИЯ ----------


@pytest.mark.parametrize(
    ("exception", "expected_status", "expected_code"),
    [
        (
            NotFoundError("ТПА №9 не найден"),
            404,
            "not_found",
        ),
        (
            AlreadyExistsError("Пресс-форма уже существует"),
            409,
            "already_exists",
        ),
        (
            BusinessRuleError("Недопустимое количество гнёзд"),
            422,
            "business_rule_error",
        ),
        (
            PermissionDeniedError(),
            403,
            "permission_denied",
        ),
        (
            AuthenticationError(),
            401,
            "authentication_error",
        ),
    ],
)
def test_application_exception(
    app: FastAPI,
    client: TestClient,
    exception: Exception,
    expected_status: int,
    expected_code: str,
) -> None:
    """Проверяет обработку собственных исключений."""

    @app.get("/test/error")
    async def raise_application_error():
        raise exception

    response = client.get("/test/error")

    error = response.json()["error"]

    assert response.status_code == expected_status
    assert error["code"] == expected_code
    assert error["message"] == str(exception)
    assert error["request_id"]
    assert error["request_id"] == response.headers["x-request-id"]


# ---------- НЕСУЩЕСТВУЮЩИЙ МАРШРУТ ----------


def test_route_not_found(client: TestClient) -> None:
    """Проверяет обработку отсутствующего маршрута."""

    response = client.get("/unknown")

    error = response.json()["error"]

    assert response.status_code == 404
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["x-request-id"]


# ---------- НЕДОПУСТИМЫЙ HTTP-МЕТОД ----------


def test_method_not_allowed(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет обработку недопустимого HTTP-метода."""

    @app.get("/imm")
    async def get_imm():
        return {"status": "ok"}

    response = client.post("/imm")

    error = response.json()["error"]

    assert response.status_code == 405
    assert error["code"] == "method_not_allowed"
    assert "GET" in response.headers["allow"]


# ---------- ОШИБКИ ВАЛИДАЦИИ ----------


def test_validation_error(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет валидацию параметров пути."""

    @app.get("/imm/{imm_id}")
    async def get_imm(imm_id: int):
        return {"imm_id": imm_id}

    response = client.get("/imm/abc")

    error = response.json()["error"]

    assert response.status_code == 422
    assert error["code"] == "validation_error"
    assert error["details"][0]["field"] == "path.imm_id"
    assert error["details"][0]["type"] == "int_parsing"
    assert error["request_id"] == response.headers["x-request-id"]


# ---------- УСПЕШНЫЙ ЗАПРОС ----------


def test_successful_request(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет корректный запрос."""

    @app.get("/imm/{imm_id}")
    async def get_imm(imm_id: int):
        return {"imm_id": imm_id}

    response = client.get("/imm/9")

    assert response.status_code == 200
    assert response.json() == {"imm_id": 9}
    assert response.headers["x-request-id"]


# ---------- УНИКАЛЬНОСТЬ REQUEST ID ----------


def test_unique_request_id(client: TestClient) -> None:
    """Проверяет уникальность идентификаторов запросов."""

    first_response = client.get("/unknown")
    second_response = client.get("/unknown")

    first_id = first_response.headers["x-request-id"]
    second_id = second_response.headers["x-request-id"]

    assert first_id
    assert second_id
    assert first_id != second_id


# ---------- НЕПРЕДВИДЕННЫЕ ИСКЛЮЧЕНИЯ ----------


def test_unhandled_exception(app: FastAPI) -> None:
    """Проверяет обработку непредвиденного исключения."""

    @app.get("/test/unhandled")
    async def raise_exception() -> None:
        raise RuntimeError("Internal sensitive information")

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:
        response = client.get("/test/unhandled")

    assert response.status_code == 500

    error = response.json()["error"]

    assert error["code"] == "internal_server_error"
    assert error["message"] == "Внутренняя ошибка сервера"
    assert error["request_id"]
    assert error["request_id"] == response.headers["x-request-id"]

    assert "Internal sensitive information" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text


# ---------- ВНУТРЕННИЕ ОШИБКИ ПРИЛОЖЕНИЯ ----------


def test_internal_application_error(
    app: FastAPI,
    client: TestClient,
) -> None:
    """Проверяет обработку внутренней ошибки приложения."""

    class InternalApplicationError(AppError):
        status_code = 500
        error_code = "internal_application_error"
        default_message = "Внутренняя ошибка приложения"

    @app.get("/test/internal")
    async def raise_exception() -> None:
        raise InternalApplicationError()

    response = client.get("/test/internal")

    assert response.status_code == 500

    error = response.json()["error"]

    assert error["code"] == "internal_application_error"
    assert error["message"] == "Внутренняя ошибка приложения"
    assert error["request_id"]
    assert error["request_id"] == response.headers["x-request-id"]
