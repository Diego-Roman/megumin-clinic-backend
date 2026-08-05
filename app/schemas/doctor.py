from datetime import datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DoctorBase(BaseModel):
    clinica_id: UUID
    especialidad_id: UUID
    nombre_completo: str = Field(..., min_length=2, max_length=150)
    duracion_consulta_minutos: int = Field(default=30, gt=0)
    precio_consulta: float = Field(..., ge=0)
    hora_inicio_jornada: time = time(8, 0)
    hora_fin_jornada: time = time(18, 0)
    dias_laborables: list[str] = Field(
        default=["lunes", "martes", "miercoles", "jueves", "viernes"]
    )
    activo: bool = True

    @model_validator(mode="after")
    def fin_debe_ser_despues_de_inicio(self) -> "DoctorBase":
        if self.hora_fin_jornada <= self.hora_inicio_jornada:
            raise ValueError("hora_fin_jornada debe ser posterior a hora_inicio_jornada")
        return self


class DoctorCreate(DoctorBase):
    pass


class DoctorUpdate(BaseModel):
    especialidad_id: UUID | None = None
    nombre_completo: str | None = Field(default=None, min_length=2, max_length=150)
    duracion_consulta_minutos: int | None = Field(default=None, gt=0)
    precio_consulta: float | None = Field(default=None, ge=0)
    hora_inicio_jornada: time | None = None
    hora_fin_jornada: time | None = None
    dias_laborables: list[str] | None = None
    activo: bool | None = None

    @model_validator(mode="after")
    def fin_debe_ser_despues_de_inicio(self) -> "DoctorUpdate":
        if self.hora_inicio_jornada and self.hora_fin_jornada:
            if self.hora_fin_jornada <= self.hora_inicio_jornada:
                raise ValueError("hora_fin_jornada debe ser posterior a hora_inicio_jornada")
        return self


class DoctorResponse(DoctorBase):
    id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
