from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SpecialtyBase(BaseModel):
    # La tabla 'especialidades' es un catálogo GLOBAL (no pertenece a ninguna clínica)
    nombre: str = Field(..., min_length=2, max_length=100)


class SpecialtyCreate(SpecialtyBase):
    pass


class SpecialtyUpdate(BaseModel):
    nombre: str | None = Field(default=None, min_length=2, max_length=100)


class SpecialtyResponse(SpecialtyBase):
    id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
