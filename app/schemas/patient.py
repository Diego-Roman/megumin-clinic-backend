from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PatientBase(BaseModel):
    clinica_id: UUID
    nombre_completo: str = Field(..., min_length=2, max_length=150)
    telefono_whatsapp: str = Field(..., min_length=10, max_length=20)

    @field_validator("telefono_whatsapp")
    @classmethod
    def phone_must_be_digits(cls, v: str) -> str:
        digits = v.replace("+", "").replace("-", "").replace(" ", "")
        if not digits.isdigit():
            raise ValueError("El teléfono solo debe contener dígitos, espacios, guiones o '+'")
        return v


class PatientCreate(PatientBase):
    pass


class PatientUpdate(BaseModel):
    nombre_completo: str | None = Field(default=None, min_length=2, max_length=150)
    telefono_whatsapp: str | None = Field(default=None, min_length=10, max_length=20)


class PatientResponse(PatientBase):
    id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
