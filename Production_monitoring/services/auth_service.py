from Production_monitoring.models.users import User
from Production_monitoring.config import DEVELOPER_USERNAME, DEVELOPER_PASSWORD
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from fastapi import HTTPException

async def authenticate_user(username: str, password: str, db: AsyncSession):
    # Сначала проверяем разработчика
    if username == DEVELOPER_USERNAME and password == DEVELOPER_PASSWORD:
        return {"username": username, "role": "developer"}
    
    # Далее проверка в базе для обычных пользователей
    stmt = select(User).where(User.username == username)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=400, detail="Пользователь не найден")

    # Проверка пароля
    if not user.verify_password(password):
        raise HTTPException(status_code=400, detail="Неверный пароль")

    return {"username": user.username, "role": user.role}
