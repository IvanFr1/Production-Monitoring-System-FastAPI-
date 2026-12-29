from sqlalchemy import REAL, Column, Enum, Integer, String
from sqlalchemy.orm import relationship

from app.database import Base


class Mould(Base):
    __tablename__ = "mould"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(20), nullable=False)
    number = Column(String(20), nullable=False, unique=True)
    owner = Column(
        Enum(
            "Menshen",
            "Lab Industries",
            "Shtraus",
            "Loreal",
            "SJonson",
            "Kudo",
            "Unilever",
            name="owner_enum",
            create_type=True,
        ),
        nullable=False,
        index=True,
    )
    moldmaker = Column(String(30), nullable=False, index=True)
    manufacture_year = Column(Integer, nullable=False, default=0)
    nominal_cavities = Column(Integer, nullable=False, default=0)
    nominal_cycle_time = Column(REAL, nullable=False, default=0)
    imm = relationship("IMM", back_populates="mould", uselist=False)
