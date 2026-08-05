from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError

from app.core.database import supabase
from app.schemas.doctor import DoctorCreate, DoctorResponse, DoctorUpdate

_TABLE = "doctores"


def create_doctor(doctor_data: DoctorCreate) -> DoctorResponse:
    payload = doctor_data.model_dump(mode="json")

    try:
        response = supabase.table(_TABLE).insert(payload).execute()
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al crear el doctor: {e.message}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase no retornó datos tras la inserción.",
        )

    return DoctorResponse(**response.data[0])


def get_doctor(doctor_id: UUID) -> DoctorResponse:
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("id", str(doctor_id))
            .maybe_single()
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al buscar el doctor: {e.message}",
        )

    if response.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor con ID '{doctor_id}' no encontrado.",
        )

    return DoctorResponse(**response.data)


def get_doctors_by_clinic(clinic_id: UUID) -> list[DoctorResponse]:
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("clinica_id", str(clinic_id))          # columna SQL: clinica_id
            .order("nombre_completo", desc=False)       # columna SQL: nombre_completo
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al listar doctores: {e.message}",
        )

    return [DoctorResponse(**row) for row in response.data]


def update_doctor(doctor_id: UUID, doctor_data: DoctorUpdate) -> DoctorResponse:
    payload = doctor_data.model_dump(exclude_none=True, mode="json")

    if not payload:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Debes enviar al menos un campo para actualizar.",
        )

    get_doctor(doctor_id)

    try:
        response = (
            supabase.table(_TABLE)
            .update(payload)
            .eq("id", str(doctor_id))
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al actualizar el doctor: {e.message}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase no retornó datos tras la actualización.",
        )

    return DoctorResponse(**response.data[0])
