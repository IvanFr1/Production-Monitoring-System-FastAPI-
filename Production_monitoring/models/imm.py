from sqlalchemy.orm import relationship, validates
from sqlalchemy import Column, Integer, String, Enum, ForeignKey
from Production_monitoring.database import Base
import re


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
        single_parent=True  # обязательно для delete-orphan
    )

    # ---- Связь с Mould ----
    mould_id = Column(Integer, ForeignKey('mould.id'), nullable=True, unique=True)
    mould = relationship('Mould', back_populates='imm', uselist=False)
