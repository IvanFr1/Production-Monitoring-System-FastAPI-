from sqlalchemy.orm import relationship, validates
from sqlalchemy import Column, Integer, String, Enum, ForeignKey
from Production_monitoring import Base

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
    column_distance = Column(String(20), nullable=False, index=True, default=0)
    plate_size = Column(String(20), nullable=False)
    central_hole_fix_side = Column(Integer, nullable=False, default=0)
    central_hole_moving_side = Column(Integer, nullable=False, default=0)
    min_mold_height = Column(Integer, nullable=False, index=True, default=0)
    max_mold_height = Column(Integer, nullable=False, index=True, default=0)
    opening_stroke = Column(Integer, nullable=False, default=0)
    max_mold_weight = Column(Integer, nullable=True)
    max_mold_weight_moving_side = Column(Integer, nullable=True, default=0)
    ejector_stroke = Column(Integer, nullable=True, default=0)
    screw_diametr = Column(Integer, nullable=False, default=0)
    screw_volume = Column(Integer, nullable=False, default=0)
    injection_pressure = Column(Integer, nullable=False, default=0)
    hydraulic_core_fix_side = Column(Integer, nullable=True, default=0)
    hydraulic_core_moving_side = Column(Integer, nullable=True, default=0)
    pneumatic_fix_side = Column(Integer,nullable=True, default=0)
    pneumatic_moving_side = Column(Integer,nullable=True, default=0)
    pneumatic_core_fix_side = Column(Integer,nullable=True, default=0)
    pneumatic_core_moving_side = Column(Integer,nullable=True)
    imm_port = Column(Integer, nullable=True)
    ip_address = Column(String(12))
    color_loader = relationship('Loader', back_populates='imm', cascade='all, delete-orphan')

    @validates('color_loader')
    def validate_loaders(self, key, loader):
        if len(self.color_loader) >= 3:
            raise ValueError('У ТПА не может быть больше 3 загрузчиков!')
        return loader

    mould_id = Column(Integer, ForeignKey('mould.id'), nullable=True, unique=True)
    mould = (relationship('mould', back_populates='imm', uselist=False))
    