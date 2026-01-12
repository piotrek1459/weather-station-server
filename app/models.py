from sqlalchemy import Column, Integer, String, Float, DateTime, Index
from datetime import datetime
from db import Base

class Measurement(Base):
    __tablename__ = "measurements"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String(64), nullable=False, index=True)
    ts = Column(DateTime(timezone=True), nullable=False, index=True)

    temperature_c = Column(Float, nullable=False)
    humidity_rh = Column(Float, nullable=False)
    pressure_hpa = Column(Float, nullable=False)
    gas_ohms = Column(Integer, nullable=False)

Index("idx_device_ts", Measurement.device_id, Measurement.ts)
