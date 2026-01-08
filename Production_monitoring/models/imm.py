from sqlalchemy.orm import relationship, validates
from sqlalchemy import Column, Integer, String, Enum, ForeignKey
from Production_monitoring.database import Base
import datetime


class IMM(Base):
    __tablename__ = "imm"

    id = Column(Integer, primary_key=True, index=True)
    number_imm = Column(Integer, nullable=False, unique=True)
    name = Column(String(50), nullable=False, index=True)

    type_imm = Column(
        Enum('Гидравлическая', 'Электрическая', 'Гибрид', name='type_imm_enum', create_type=True),
        nullable=False,
        index=True,
    )

    tonnage_imm = Column(Integer, nullable=False, index=True, default=0)
    manufacture_year_imm = Column(Integer, nullable=False, default=0)

    # ---- IP и порты ----
    mould_ip_address = Column(String(15), nullable=True)
    mould_port = Column(Integer, nullable=True)
    loader_ip_address = Column(String(15), nullable=True)
    loader_port = Column(Integer, nullable=True)

    # ---- Связи с Loader (one-to-many) ----
    loaders = relationship(
        'Loader',
        back_populates='imm',
        cascade='all, delete-orphan',
        single_parent=True
    )

    # ---- Связь с Mould ----
    mould_id = Column(Integer, ForeignKey('mould.id'), nullable=True, unique=True)
    mould = relationship('Mould', back_populates='imm', uselist=False)

    # =======================
    # Валидация полей
    # =======================
    @validates('manufacture_year_imm')
    def validate_year(self, key, year):
        current_year = datetime.datetime.now().year
        if year < 1950 or year > current_year:
            raise ValueError(f"Год производства должен быть между 1950 и {current_year}")
        return year

    @validates('tonnage_imm')
    def validate_tonnage(self, key, tonnage):
        if tonnage <= 0:
            raise ValueError("Тоннаж должен быть больше 0")
        return tonnage

    @validates('number_imm')
    def validate_number(self, key, number):
        if number < 1:
            raise ValueError("Номер ТПА должен быть >= 1")
        return number
