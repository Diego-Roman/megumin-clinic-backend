from uuid import UUID

from fastapi import APIRouter, Query

from app.schemas.patient import PatientCreate, PatientResponse, PatientUpdate
from app.services.patient_service import (
    create_patient,
    get_patient,
    get_patient_by_phone,
    get_patients_by_clinic,
    update_patient,
)

router = APIRouter(prefix="/patients", tags=["Patients"])


@router.post("/", response_model=PatientResponse, status_code=201)
def create(body: PatientCreate):
    return create_patient(body)


# Rutas específicas ANTES de /{patient_id}
@router.get("/clinic/{clinic_id}", response_model=list[PatientResponse])
def by_clinic(clinic_id: UUID):
    return get_patients_by_clinic(clinic_id)


@router.get("/by-phone/{clinic_id}", response_model=PatientResponse)
def by_phone(
    clinic_id: UUID,
    telefono_whatsapp: str = Query(
        ..., description="Número de WhatsApp del paciente (mínimo 10 dígitos)"
    ),
):
    return get_patient_by_phone(clinic_id, telefono_whatsapp)


@router.get("/{patient_id}", response_model=PatientResponse)
def get(patient_id: UUID):
    return get_patient(patient_id)


@router.put("/{patient_id}", response_model=PatientResponse)
def update(patient_id: UUID, body: PatientUpdate):
    return update_patient(patient_id, body)
