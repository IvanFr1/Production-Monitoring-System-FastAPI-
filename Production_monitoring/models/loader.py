from sqlalchemy.orm import relationship
from sqlalchemy import Column, Integer, String, Enum, ForeignKey
from Production_monitoring import Base

class Loader(Base):
    __tablename__ = 'color_loader'

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(20), nullable=True)
    type_loader = Column(Enum('Гравиметрический', 'Волюметрический', name='type_loader_enum', create_type=True),
                         nullable=False,
                         index=True
    )
    additive = Column(String(30), nullable=False)
    color_percent = Column(Integer, nullable=True, index=True)
    port = Column(Integer, nullable=False)
    ip_address = Column(String(12))
    imm_id = Column(Integer, ForeignKey('imm.id'), nullable=True)
    imm = relationship('imm', back_populates='color_loader')
