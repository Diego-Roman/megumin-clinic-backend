import asyncio
import logging

from app.core.database import supabase

logger = logging.getLogger(__name__)

_TABLE = "historial_chats"


async def get_history(
    whatsapp_session_id: str,
    numero_paciente: str,
    limit: int = 15,
) -> list[dict]:
    """Fetches up to `limit` prior messages, returned in chronological order."""
    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .select("rol, mensaje")
            .eq("whatsapp_session_id", whatsapp_session_id)
            .eq("numero_paciente", numero_paciente)
            .order("fecha_creacion", desc=True)
            .limit(limit)
            .execute(),
        )
        rows = result.data or []
        return [{"role": r["rol"], "content": r["mensaje"]} for r in reversed(rows)]
    except Exception as exc:
        logger.error("Failed to fetch history for %s/%s: %s", whatsapp_session_id, numero_paciente, exc)
        return []


async def save_message(
    whatsapp_session_id: str,
    numero_paciente: str,
    rol: str,
    mensaje: str,
) -> None:
    loop = asyncio.get_event_loop()
    try:
        await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .insert({
                "whatsapp_session_id": whatsapp_session_id,
                "numero_paciente": numero_paciente,
                "rol": rol,
                "mensaje": mensaje,
            })
            .execute(),
        )
        logger.debug("Saved %s message for %s", rol, numero_paciente)
    except Exception as exc:
        logger.error("Failed to save %s message for %s: %s", rol, numero_paciente, exc)
