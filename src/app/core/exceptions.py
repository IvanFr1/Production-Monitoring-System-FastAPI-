class AppError(Exception):
    """Базовое исключение приложения."""

    status_code: int = 500
    error_code: str = "application_error"
    default_message: str = "Внутренняя ошибка приложения"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class NotFoundError(AppError):
    """Запрашиваемый объект не найден."""

    status_code = 404
    error_code = "not_found"
    default_message = "Объект не найден"


class AlreadyExistsError(AppError):
    """Объект с указанными параметрами уже существует."""

    status_code = 409
    error_code = "already_exists"
    default_message = "Объект уже существует"


class PermissionDeniedError(AppError):
    """Недостаточно прав для выполнения операции."""

    status_code = 403
    error_code = "permission_denied"
    default_message = "Недостаточно прав"


class AuthenticationError(AppError):
    """Ошибка аутентификации пользователя."""

    status_code = 401
    error_code = "authentication_error"
    default_message = "Неверный логин или пароль"


class BusinessRuleError(AppError):
    """Нарушение бизнес-правил приложения."""

    status_code = 422
    error_code = "business_rule_error"
    default_message = "Нарушение бизнес-правил"


class EquipmentConnectionError(AppError):
    """Ошибка подключения к оборудованию."""

    status_code = 503
    error_code = "equipment_connection_error"
    default_message = "Оборудование недоступно"


class DatabaseError(AppError):
    """Ошибка доступности базы данных."""

    status_code = 503
    error_code = "database_unavailable"
    default_message = "База данных временно недоступна"
    