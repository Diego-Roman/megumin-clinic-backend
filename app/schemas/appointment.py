from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

AppointmentStatus = Literal["pendiente", "confirmada", "cancelada", "asistida"]


class AppointmentBase(BaseModel):
    clinica_id: UUID
    doctor_id: UUID
    paciente_id: UUID
    fecha_hora_inicio: datetime
    fecha_hora_fin: datetime
    estado: AppointmentStatus = "pendiente"

    @model_validator(mode="after")
    def fin_debe_ser_despues_de_inicio(self) -> "AppointmentBase":
        if self.fecha_hora_fin <= self.fecha_hora_inicio:
            raise ValueError("fecha_hora_fin debe ser posterior a fecha_hora_inicio")
        return self


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentUpdate(BaseModel):
    fecha_hora_inicio: datetime | None = None
    fecha_hora_fin: datetime | None = None
    estado: AppointmentStatus | None = None

    @model_validator(mode="after")
    def fin_debe_ser_despues_de_inicio(self) -> "AppointmentUpdate":
        if self.fecha_hora_inicio and self.fecha_hora_fin:
            if self.fecha_hora_fin <= self.fecha_hora_inicio:
                raise ValueError("fecha_hora_fin debe ser posterior a fecha_hora_inicio")
        return self


class AppointmentResponse(AppointmentBase):
    id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
