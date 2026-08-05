from fastapi import FastAPI

from app.api.routers import appointments, clinics, doctors, patients, whatsapp_manager, whatsapp_webhook

app = FastAPI(
    title="Megumin Clinic OS API",
    description="Backend principal para el SaaS de agendamiento médico de Rikka Solutions",
    version="1.0.0",
)

_API_PREFIX = "/api/v1"

app.include_router(clinics.router, prefix=_API_PREFIX)
app.include_router(doctors.router, prefix=_API_PREFIX)
app.include_router(patients.router, prefix=_API_PREFIX)
app.include_router(appointments.router, prefix=_API_PREFIX)
app.include_router(whatsapp_manager.router, prefix=_API_PREFIX)
app.include_router(whatsapp_webhook.router, prefix=_API_PREFIX)


@app.get("/", tags=["Health"])
def health_check():
    return {"status": "ok", "mensaje": "Megumin Clinic OS está en línea."}
