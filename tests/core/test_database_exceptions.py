import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError


class MockDatabaseError(Exception):
    """Имитирует ошибку драйвера PostgreSQL."""

    def __init__(self, sqlstate: str) -> None:
        super().__init__("Test database error")
        self.sqlstate = sqlstate


@pytest.mark.parametrize(
    ("exception", "expected_status", "expected_code"),
    [
        (
            IntegrityError(
                "INSERT INTO users",
                {"password": "test_secret"},
                MockDatabaseError("23505"),
            ),
            409,
            "unique_violation",
        ),
        (
            IntegrityError(
                "DELETE FROM mould",
                {},
                MockDatabaseError("23503"),
            ),
            409,
            "foreign_key_violation",
        ),
        (
            SQLAlchemyTimeoutError("Connection timeout"),
            503,
            "database_timeout",
        ),
        (
            OperationalError(
                None,
                None,
                MockDatabaseError("08006"),
            ),
            503,
            "database_unavailable",
        ),
        (
            SQLAlchemyError("Internal database error"),
            500,
            "database_error",
        ),
    ],
)
def test_database_exception_handler(
    app: FastAPI,
    exception: SQLAlchemyError,
    expected_status: int,
    expected_code: str,
) -> None:
    """Проверяет обработку исключений SQLAlchemy."""

    @app.get("/test/database")
    async def raise_database_error():
        raise exception

    with TestClient(app) as client:
        response = client.get("/test/database")

    data = response.json()
    error = data["error"]

    assert response.status_code == expected_status
    assert error["code"] == expected_code
    assert error["request_id"]
    assert error["request_id"] == response.headers["x-request-id"]

    assert "test_secret" not in response.text
    assert "INSERT INTO" not in response.text
    assert "DELETE FROM" not in response.text
