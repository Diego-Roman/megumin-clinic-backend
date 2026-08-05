from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError

from app.core.database import supabase
from app.schemas.clinic import ClinicCreate, ClinicResponse, ClinicUpdate

_TABLE = "clinicas"


def create_clinic(clinic_data: ClinicCreate) -> ClinicResponse:
    payload = clinic_data.model_dump(mode="json")

    try:
        response = supabase.table(_TABLE).insert(payload).execute()
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al crear la clínica: {e.message}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase no retornó datos tras la inserción.",
        )

    return ClinicResponse(**response.data[0])


def get_clinic(clinic_id: UUID) -> ClinicResponse:
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("id", str(clinic_id))
            .maybe_single()
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al buscar la clínica: {e.message}",
        )

    if response.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Clínica con ID '{clinic_id}' no encontrada.",
        )

    return ClinicResponse(**response.data)


def get_clinic_by_whatsapp(whatsapp_session_id: str) -> ClinicResponse:
    """
    Punto de entrada para el webhook de WhatsApp.
    Identifica a qué clínica pertenece un mensaje entrante
    antes de procesarlo.
    """
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("whatsapp_session_id", whatsapp_session_id)
            .maybe_single()
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al buscar por WhatsApp: {e.message}",
        )

    if response.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe ninguna clínica con la sesión de WhatsApp '{whatsapp_session_id}'.",
        )

    return ClinicResponse(**response.data)


def update_clinic(clinic_id: UUID, clinic_data: ClinicUpdate) -> ClinicResponse:
    payload = clinic_data.model_dump(exclude_none=True, mode="json")

    if not payload:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Debes enviar al menos un campo para actualizar.",
        )

    get_clinic(clinic_id)

    try:
        response = (
            supabase.table(_TABLE)
            .update(payload)
            .eq("id", str(clinic_id))
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al actualizar la clínica: {e.message}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase no retornó datos tras la actualización.",
        )

    return ClinicResponse(**response.data[0])
