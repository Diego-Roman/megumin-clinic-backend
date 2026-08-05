from datetime import date as date_type, datetime, time, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError

from app.core.database import supabase
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentResponse,
    AppointmentStatus,
)

_TABLE = "citas"
_TABLE_DOCTORS = "doctores"


# ---------------------------------------------------------------------------
# Helpers privados
# ---------------------------------------------------------------------------

def _parse_dt(value: str) -> datetime:
    """Parsea un string ISO de Supabase manejando el sufijo 'Z' y '+00:00'."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _check_doctor_overlap(doctor_id: UUID, start: datetime, end: datetime) -> None:
    """
    Lanza HTTP 400 si el doctor ya tiene una cita no-cancelada cuyo
    rango [fecha_hora_inicio, fecha_hora_fin] se superponga con [start, end].

    Condición matemática de overlap entre dos intervalos [A,B] y [C,D]:
        A < D  AND  B > C
    → existing_start < new_end  AND  existing_end > new_start
    """
    try:
        response = (
            supabase.table(_TABLE)
            .select("id, fecha_hora_inicio, fecha_hora_fin")
            .eq("doctor_id", str(doctor_id))
            .neq("estado", "cancelada")
            .lt("fecha_hora_inicio", end.isoformat())    # existing_start < new_end
            .gt("fecha_hora_fin", start.isoformat())     # existing_end   > new_start
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error al verificar disponibilidad del doctor: {e.message}",
        )

    if response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El doctor ya tiene un compromiso en este horario.",
        )


def _get_doctor_schedule_info(doctor_id: UUID) -> dict:
    """
    Recupera solo los campos de jornada del doctor necesarios para calcular
    disponibilidad. Consulta la tabla directamente para evitar dependencias
    cruzadas entre servicios.
    """
    try:
        response = (
            supabase.table(_TABLE_DOCTORS)
            .select("hora_inicio_jornada, hora_fin_jornada, duracion_consulta_minutos, activo")
            .eq("id", str(doctor_id))
            .maybe_single()
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error al obtener datos del doctor: {e.message}",
        )

    if response.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor con ID '{doctor_id}' no encontrado.",
        )

    if not response.data.get("activo", True):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El doctor no está activo y no acepta citas.",
        )

    return response.data


# ---------------------------------------------------------------------------
# CRUD principal
# ---------------------------------------------------------------------------

def create_appointment(appointment_data: AppointmentCreate) -> AppointmentResponse:
    # ── Seguro anti-choques ──────────────────────────────────────────────────
    _check_doctor_overlap(
        appointment_data.doctor_id,
        appointment_data.fecha_hora_inicio,
        appointment_data.fecha_hora_fin,
    )

    payload = appointment_data.model_dump(mode="json")

    try:
        response = supabase.table(_TABLE).insert(payload).execute()
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al crear la cita: {e.message}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase no retornó datos tras la inserción.",
        )

    return AppointmentResponse(**response.data[0])


def get_appointment(appointment_id: UUID) -> AppointmentResponse:
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("id", str(appointment_id))
            .maybe_single()
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al buscar la cita: {e.message}",
        )

    if response.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cita con ID '{appointment_id}' no encontrada.",
        )

    return AppointmentResponse(**response.data)


def update_appointment_status(
    appointment_id: UUID, new_status: AppointmentStatus
) -> AppointmentResponse:
    """
    Transición de estado de una cita.
    Usado por el scheduler de recordatorios WhatsApp y el dashboard.
    """
    get_appointment(appointment_id)

    try:
        response = (
            supabase.table(_TABLE)
            .update({"estado": new_status})
            .eq("id", str(appointment_id))
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al actualizar el estado: {e.message}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase no retornó datos tras la actualización.",
        )

    return AppointmentResponse(**response.data[0])


def get_appointments_by_clinic(clinic_id: UUID) -> list[AppointmentResponse]:
    """Motor principal del calendario del Dashboard Next.js."""
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("clinica_id", str(clinic_id))
            .order("fecha_hora_inicio", desc=False)
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al listar citas: {e.message}",
        )

    return [AppointmentResponse(**row) for row in response.data]


def get_appointments_by_doctor_and_date(
    doctor_id: UUID,
    date_start: datetime,
    date_end: datetime,
) -> list[AppointmentResponse]:
    """
    Busca la agenda ocupada de un doctor en un rango de tiempo.
    La IA usa esto para detectar huecos antes de ofrecer turnos.
    """
    if date_end <= date_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="date_end debe ser posterior a date_start.",
        )

    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("doctor_id", str(doctor_id))
            .gte("fecha_hora_inicio", date_start.isoformat())
            .lte("fecha_hora_inicio", date_end.isoformat())
            .order("fecha_hora_inicio", desc=False)
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al consultar la agenda del doctor: {e.message}",
        )

    return [AppointmentResponse(**row) for row in response.data]


# ---------------------------------------------------------------------------
# Calculadora de disponibilidad (motor para la IA)
# ---------------------------------------------------------------------------

def get_available_slots(doctor_id: UUID, date: str) -> list[str]:
    """
    Retorna los bloques horarios libres de un doctor en un día específico.

    Algoritmo:
    1. Obtiene la jornada y duración de consulta del doctor.
    2. Obtiene todas las citas del doctor ese día (no canceladas).
    3. Genera todos los bloques teóricos dentro de la jornada.
    4. Descarta cualquier bloque que solape con una cita existente.
       Una cita puede abarcar N bloques (ej. cirugía de 2h con slots de 30min).
    5. Retorna lista de strings ["09:00", "09:30", "11:00", ...].

    Nota: los horarios se trabajan en UTC puro. El cliente frontend
    es responsable de la conversión a hora local de la clínica.
    """
    # ── Validar y parsear la fecha ───────────────────────────────────────────
    try:
        target_date = date_type.fromisoformat(date)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Formato de fecha inválido. Usa YYYY-MM-DD (ej. 2026-06-15).",
        )

    # ── Obtener jornada del doctor ───────────────────────────────────────────
    doctor_info = _get_doctor_schedule_info(doctor_id)
    slot_minutes: int = doctor_info["duracion_consulta_minutos"]
    hora_inicio: time = time.fromisoformat(doctor_info["hora_inicio_jornada"])
    hora_fin: time = time.fromisoformat(doctor_info["hora_fin_jornada"])

    # ── Obtener citas existentes ese día (no canceladas) ────────────────────
    day_start = datetime.combine(target_date, time.min, tzinfo=timezone.utc)
    day_end = datetime.combine(target_date, time.max, tzinfo=timezone.utc)

    try:
        response = (
            supabase.table(_TABLE)
            .select("fecha_hora_inicio, fecha_hora_fin")
            .eq("doctor_id", str(doctor_id))
            .neq("estado", "cancelada")
            .gte("fecha_hora_inicio", day_start.isoformat())
            .lte("fecha_hora_inicio", day_end.isoformat())
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error al obtener citas del doctor: {e.message}",
        )

    # Convertir strings de Supabase a datetimes con timezone
    existing: list[tuple[datetime, datetime]] = [
        (_parse_dt(row["fecha_hora_inicio"]), _parse_dt(row["fecha_hora_fin"]))
        for row in response.data
    ]

    # ── Generar y filtrar bloques teóricos ───────────────────────────────────
    slot_duration = timedelta(minutes=slot_minutes)
    jornada_inicio = datetime.combine(target_date, hora_inicio, tzinfo=timezone.utc)
    jornada_fin = datetime.combine(target_date, hora_fin, tzinfo=timezone.utc)

    available: list[str] = []
    cursor = jornada_inicio

    while cursor + slot_duration <= jornada_fin:
        slot_end = cursor + slot_duration

        # Overlap: slot ocupa si  cursor < appt_end  AND  slot_end > appt_start
        is_occupied = any(
            cursor < appt_end and slot_end > appt_start
            for appt_start, appt_end in existing
        )

        if not is_occupied:
            available.append(cursor.strftime("%H:%M"))

        cursor += slot_duration

    return available
