import logging

import httpx
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.core.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/whatsapp", tags=["WhatsApp Manager"])

_evolution_client = httpx.AsyncClient(
    base_url=settings.EVOLUTION_API_URL,
    headers={"apikey": settings.EVOLUTION_API_APIKEY},
    timeout=60.0,
)


class CreateInstanceRequest(BaseModel):
    instance_name: str


class CreateInstanceResponse(BaseModel):
    instance_name: str
    status: str
    qr_base64: str


@router.post(
    "/create-instance",
    response_model=CreateInstanceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_instance(body: CreateInstanceRequest) -> CreateInstanceResponse:
    """
    Creates a WhatsApp instance via Evolution API and returns the QR code
    included directly in the creation response.
    """
    try:
        resp = await _evolution_client.post(
            "/instance/create",
            json={
                "instanceName": body.instance_name,
                "qrcode": True,
                "integration": "WHATSAPP-BAILEYS",
            },
        )
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=exc.response.status_code,
            detail=f"Evolution API error: {exc.response.text}",
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Could not reach Evolution API: {exc}",
        )

    data = resp.json()
    qr_base64: str = data.get("qrcode", {}).get("base64") or ""

    if not qr_base64:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "msg": "Evolution API did not return a QR code.",
                "evolution_status": resp.status_code,
                "evolution_body": data,
            },
        )

    logger.info("Instance '%s' created with QR (len=%d).", body.instance_name, len(qr_base64))

    return CreateInstanceResponse(
        instance_name=body.instance_name,
        status=data.get("instance", {}).get("status", "connecting"),
        qr_base64=qr_base64,
    )
