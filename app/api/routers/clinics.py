from uuid import UUID

from fastapi import APIRouter

from app.schemas.clinic import ClinicCreate, ClinicResponse, ClinicUpdate
from app.services.clinic_service import (
    create_clinic,
    get_clinic,
    get_clinic_by_whatsapp,
    update_clinic,
)

router = APIRouter(prefix="/clinics", tags=["Clinics"])


@router.post("/", response_model=ClinicResponse, status_code=201)
def create(body: ClinicCreate):
    return create_clinic(body)


# Ruta específica ANTES de /{clinic_id} para evitar conflicto de paths
@router.get("/by-whatsapp/{whatsapp_session_id}", response_model=ClinicResponse)
def by_whatsapp(whatsapp_session_id: str):
    return get_clinic_by_whatsapp(whatsapp_session_id)


@router.get("/{clinic_id}", response_model=ClinicResponse)
def get(clinic_id: UUID):
    return get_clinic(clinic_id)


@router.put("/{clinic_id}", response_model=ClinicResponse)
def update(clinic_id: UUID, body: ClinicUpdate):
    return update_clinic(clinic_id, body)
