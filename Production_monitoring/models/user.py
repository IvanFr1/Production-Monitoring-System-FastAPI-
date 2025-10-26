from sqlalchemy import Column, Integer, String, DateTime, Enum, Boolean
from sqlalchemy.sql import func
from Production_monitoring.security import get_password_hash, verify_password
from typing import cast
from Production_monitoring.database import Base



class User(Base):
    __tablename__ = 'users'

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), nullable=False, unique=True)
    email = Column(String(50), nullable=False, unique=True)
    _password = Column(String(255), nullable=False)
    role = Column(Enum('Начальник смены', 'Технолог', 'Механик', 'Админ', name='user_roles_enum'))
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_login = Column(DateTime(timezone=True))
    

    @property
    def password(self):
        raise AttributeError("Пароль не доступен для чтения")

    @password.setter
    def password(self, plain_password: str) -> None:
        self._password = get_password_hash(plain_password)

    
    def verify_password(self, plain_password: str) -> bool:
        hashed_password = cast(str, self._password)
        return verify_password(plain_password, hashed_password)
    