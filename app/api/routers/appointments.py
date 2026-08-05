from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentResponse,
    AppointmentStatus,
)
from app.services.appointment_service import (
    create_appointment,
    get_appointment,
    get_appointments_by_clinic,
    get_appointments_by_doctor_and_date,
    get_available_slots,
    update_appointment_status,
)

router = APIRouter(prefix="/appointments", tags=["Appointments"])


class StatusUpdateBody(BaseModel):
    estado: AppointmentStatus


@router.post("/", response_model=AppointmentResponse, status_code=201)
def create(body: AppointmentCreate):
    return create_appointment(body)


# Rutas específicas ANTES de /{appointment_id}
@router.get("/clinic/{clinic_id}", response_model=list[AppointmentResponse])
def by_clinic(clinic_id: UUID):
    return get_appointments_by_clinic(clinic_id)


@router.get("/doctor/{doctor_id}/schedule", response_model=list[AppointmentResponse])
def doctor_schedule(
    doctor_id: UUID,
    date_start: datetime = Query(
        ..., description="Inicio del rango en ISO 8601 (ej. 2026-06-01T09:00:00)"
    ),
    date_end: datetime = Query(
        ..., description="Fin del rango en ISO 8601 (ej. 2026-06-01T18:00:00)"
    ),
):
    return get_appointments_by_doctor_and_date(doctor_id, date_start, date_end)


@router.get("/doctor/{doctor_id}/available-slots", response_model=list[str])
def available_slots(
    doctor_id: UUID,
    date: str = Query(
        ..., description="Fecha a consultar en formato YYYY-MM-DD (ej. 2026-06-15)"
    ),
):
    """
    Retorna los bloques horarios libres del doctor en el día indicado.
    La IA usa este endpoint para ofrecer turnos disponibles al paciente por WhatsApp.
    """
    return get_available_slots(doctor_id, date)


@router.get("/{appointment_id}", response_model=AppointmentResponse)
def get(appointment_id: UUID):
    return get_appointment(appointment_id)


@router.put("/{appointment_id}/status", response_model=AppointmentResponse)
def change_status(appointment_id: UUID, body: StatusUpdateBody):
    return update_appointment_status(appointment_id, body.estado)
