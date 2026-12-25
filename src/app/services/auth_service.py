from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.users import User


settings = get_settings()


async def authenticate_user(
    username: str,
    password: str,
    db: AsyncSession,
) -> dict[str, str] | None:
    """Проверяет учётные данные пользователя."""

    # Проверка учётной записи разработчика
    if (
        username == settings.auth.developer_username
        and password == settings.auth.developer_password.get_secret_value()
    ):
        return {
            "username": username,
            "role": "developer",
        }

    # Поиск пользователя в базе данных
    stmt = select(User).where(User.username == username)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    # Проверка пароля
    if user is None or not user.verify_password(password):
        return None

    return {
        "username": user.username,
        "role": user.role,
    }
