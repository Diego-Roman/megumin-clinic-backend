from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ClinicBase(BaseModel):
    nombre_comercial: str = Field(..., min_length=2, max_length=100)
    plan_type: Literal["Starter", "Pro", "Enterprise"]
    whatsapp_session_id: str | None = Field(
        default=None,
        description="ID de sesión de WhatsApp Business asociado a esta clínica.",
    )


class ClinicCreate(ClinicBase):
    pass


class ClinicUpdate(BaseModel):
    nombre_comercial: str | None = Field(default=None, min_length=2, max_length=100)
    plan_type: Literal["Starter", "Pro", "Enterprise"] | None = None
    whatsapp_session_id: str | None = None


class ClinicResponse(ClinicBase):
    id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
