from sqlalchemy import Column, Integer, String
from Production_monitoring.database import Base
from passlib.hash import bcrypt

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False)  # "guest", "shift_leader", "admin", "developer"

    def verify_password(self, password: str) -> bool:
        """Проверяет пароль пользователя"""
        # используем self.password_hash как строку
        return bcrypt.verify(password, str(self.password_hash))

    @staticmethod
    def hash_password(password: str) -> str:
        """Хэширует пароль для сохранения в БД"""
        return bcrypt.hash(password)
