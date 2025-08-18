from sqlalchemy import Column, Integer, String, Enum, Float
from sqlalchemy.orm import relationship
from Production_monitoring import Base


class Mould(Base):
    __tablename__ = 'mould'

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(20), nullable=False)
    number = Column(Integer, nullable=False, default=0)
    owner = Column(Enum('Menshen', 'Lab Industries', 'Shtraus', 'Loreal', 'SJonson', 'Kudo', name='owner_enum', create_type=True),
                   nullable=False,
                   index=True
    )
    moldmaker = Column(String(30), nullable=False, index=True)
    manufacture_year = Column(Integer, nullable=False, default=0)
    cycles_count = Column(Integer, nullable=False, default=0)
    nominal_cavities = Column(Integer, nullable=False, default=0)
    current_cavities = Column(Integer, nullable=False, default=0)
    nominal_cycle_time = Column(Float(5), nullable=False, default=0)
    current_cycle_time = Column(Float(5), nullable=False, default=0)
    mould_weight = Column(Integer, nullable=False, default=0)
    length = Column(Integer, nullable=False, default=0)
    width = Column(Integer, nullable=False, default=0)
    mould_tonnage = Column(Integer, nullable=False, default=0)
    nozzle_types = Column(Enum('Pneumatic', 'Open', name='nozzle_types_enum', create_type=True),
                          nullable=False,
                          index=True
    )
    sprue_bashing = Column(Enum('Погружное', 'Радиусное', name='nozzle_types_enum', create_type=True),
                           nullable=False
    )
    shot_volume = Column(Integer, nullable=False, default=0)
    central_ring_moving_side = Column(Integer, nullable=False, default=0)
    central_ring_fix_side = Column(Integer, nullable=False, default=0)
    hydravlic_core_fix_side = Column(Integer, nullable=False, default=0)
    hydravlic_core_moving_side = Column(Integer, nullable=False, default=0)
    pneumatic_core_fix_side = Column(Integer, nullable=False, default=0)
    pneumatic_core_moving_side = Column(Integer, nullable=False, default=0)
    pneumatic_fix_side = Column(Integer, nullable=False, default=0)
    pneumatic_moving_side = Column(Integer, nullable=False, default=0)
    imm = relationship('imm', back_populates='mould', uselist=False)
