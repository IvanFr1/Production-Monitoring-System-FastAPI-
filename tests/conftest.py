from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.exception_handlers import register_exception_handlers
from app.middlewares.logging_middleware import LoggingMiddleware


@pytest.fixture
def app() -> FastAPI:
    """Создаёт изолированное тестовое приложение."""

    application = FastAPI(debug=False)

    application.add_middleware(LoggingMiddleware)

    register_exception_handlers(application)

    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """Создаёт HTTP-клиент для тестирования приложения."""

    with TestClient(app) as test_client:
        yield test_client
