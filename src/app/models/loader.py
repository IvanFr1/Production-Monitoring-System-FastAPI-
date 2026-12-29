from sqlalchemy import Column, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.database import Base


class Loader(Base):
    __tablename__ = "loader"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(20), nullable=True)
    type_loader = Column(
        Enum(
            "Гравиметрический",
            "Волюметрический",
            name="type_loader_enum",
            create_type=True,
        ),
        nullable=False,
        index=True,
    )
    additive = Column(String(30), nullable=False)
    color = Column(String(30), nullable=False)
    additive_percent = Column(Integer, nullable=True, index=True)
    color_percent = Column(Integer, nullable=True, index=True)

    # ---- связь с IMM ----
    imm_id = Column(Integer, ForeignKey("imm.id"), nullable=True)
    imm = relationship("IMM", back_populates="loaders")

    # ---- IP и порт ----
    loader_ip_address = Column(String(15), nullable=True)
    loader_port = Column(Integer, nullable=True)
