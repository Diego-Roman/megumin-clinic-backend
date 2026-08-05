from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError

from app.core.database import supabase
from app.schemas.patient import PatientCreate, PatientResponse, PatientUpdate

_TABLE = "pacientes"


def create_patient(patient_data: PatientCreate) -> PatientResponse:
    payload = patient_data.model_dump(mode="json")

    try:
        response = supabase.table(_TABLE).insert(payload).execute()
    except APIError as e:
        # El constraint unique(clinica_id, telefono_whatsapp) devuelve código 23505
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al registrar el paciente: {e.message}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase no retornó datos tras la inserción.",
        )

    return PatientResponse(**response.data[0])


def get_patient(patient_id: UUID) -> PatientResponse:
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("id", str(patient_id))
            .maybe_single()
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al buscar el paciente: {e.message}",
        )

    if response.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Paciente con ID '{patient_id}' no encontrado.",
        )

    return PatientResponse(**response.data)


def get_patient_by_phone(clinic_id: UUID, telefono_whatsapp: str) -> PatientResponse:
    """
    Identifica si un número de WhatsApp ya tiene historial en esta clínica.
    Punto de entrada clave para el webhook: distingue entre un paciente
    conocido y uno nuevo antes de procesar su mensaje.
    Aprovecha el constraint unique(clinica_id, telefono_whatsapp) de la BD.
    """
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("clinica_id", str(clinic_id))           # columna SQL: clinica_id
            .eq("telefono_whatsapp", telefono_whatsapp)  # columna SQL: telefono_whatsapp
            .maybe_single()
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al buscar por teléfono: {e.message}",
        )

    if response.data is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe un paciente con el teléfono '{telefono_whatsapp}' en esta clínica.",
        )

    return PatientResponse(**response.data)


def update_patient(patient_id: UUID, patient_data: PatientUpdate) -> PatientResponse:
    payload = patient_data.model_dump(exclude_none=True, mode="json")

    if not payload:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Debes enviar al menos un campo para actualizar.",
        )

    get_patient(patient_id)

    try:
        response = (
            supabase.table(_TABLE)
            .update(payload)
            .eq("id", str(patient_id))
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al actualizar el paciente: {e.message}",
        )

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase no retornó datos tras la actualización.",
        )

    return PatientResponse(**response.data[0])


def get_patients_by_clinic(clinic_id: UUID) -> list[PatientResponse]:
    try:
        response = (
            supabase.table(_TABLE)
            .select("*")
            .eq("clinica_id", str(clinic_id))           # columna SQL: clinica_id
            .order("nombre_completo", desc=False)        # columna SQL: nombre_completo
            .execute()
        )
    except APIError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error de base de datos al listar pacientes: {e.message}",
        )

    return [PatientResponse(**row) for row in response.data]
