from uuid import UUID

from fastapi import APIRouter

from app.schemas.doctor import DoctorCreate, DoctorResponse, DoctorUpdate
from app.services.doctor_service import (
    create_doctor,
    get_doctor,
    get_doctors_by_clinic,
    update_doctor,
)

router = APIRouter(prefix="/doctors", tags=["Doctors"])


@router.post("/", response_model=DoctorResponse, status_code=201)
def create(body: DoctorCreate):
    return create_doctor(body)


# Ruta específica ANTES de /{doctor_id}
@router.get("/clinic/{clinic_id}", response_model=list[DoctorResponse])
def by_clinic(clinic_id: UUID):
    return get_doctors_by_clinic(clinic_id)


@router.get("/{doctor_id}", response_model=DoctorResponse)
def get(doctor_id: UUID):
    return get_doctor(doctor_id)


@router.put("/{doctor_id}", response_model=DoctorResponse)
def update(doctor_id: UUID, body: DoctorUpdate):
    return update_doctor(doctor_id, body)
