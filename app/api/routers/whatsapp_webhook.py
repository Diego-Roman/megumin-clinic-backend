import asyncio
import logging
from typing import Any

import httpx
from fastapi import APIRouter, BackgroundTasks
from openai import OpenAIError
from pydantic import BaseModel, ConfigDict

from app.core.config import settings
from app.services.chat_history_service import get_history, save_message
from app.services.clinic_context_service import build_system_prompt, get_clinic_context
from app.services.llm_service import chat, chat_with_tools
from app.services.whatsapp_appointment_tools import APPOINTMENT_TOOLS, dispatch_tool

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["WhatsApp Webhooks"])

_FALLBACK_INSTANCE = "MeguminInstance"

# Module-level client reuses the connection pool across all background tasks.
_evolution_client = httpx.AsyncClient(
    base_url=settings.EVOLUTION_API_URL,
    headers={"apikey": settings.EVOLUTION_API_APIKEY},
    timeout=10.0,
)


# ---------------------------------------------------------------------------
# Pydantic models — Evolution API webhook payload (relevant fields only)
# ---------------------------------------------------------------------------

class _MessageKey(BaseModel):
    model_config = ConfigDict(extra="ignore")
    remoteJid: str = ""
    fromMe: bool = False


class _MessageBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    conversation: str | None = None
    extendedTextMessage: dict[str, Any] | None = None


class _EventData(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: _MessageKey | None = None
    message: _MessageBody | None = None
    pushName: str | None = None


class EvolutionEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    event: str = ""
    instance: str | None = None
    data: _EventData | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Keywords that signal the patient intends to schedule, check or cancel.
# When detected, tool_choice is set to "required" so the LLM cannot skip
# the database lookup and hallucinate appointment times.
_SCHEDULING_KEYWORDS: frozenset[str] = frozenset({
    "cita", "turno", "horario", "hora", "agendar", "agenda", "reservar",
    "disponib", "cancelar", "cancel", "cuando", "fecha", "mañana", "hoy",
    "próximo", "proximo", "semana", "libre", "quiero", "puedo", "necesito",
})


def _has_scheduling_intent(text: str) -> bool:
    """Returns True when the message likely involves scheduling or cancellation."""
    lower = text.lower()
    return any(kw in lower for kw in _SCHEDULING_KEYWORDS)


def _extract_text(message: _MessageBody | None) -> str | None:
    if message is None:
        return None
    if message.conversation:
        return message.conversation
    if message.extendedTextMessage:
        return message.extendedTextMessage.get("text")
    return None


async def send_whatsapp_message(phone: str, text: str, instance: str) -> None:
    """Sends a text message via Evolution API to the given phone number."""
    endpoint = f"/message/sendText/{instance}"
    logger.info("Calling Evolution API | url=%s%s phone=%s", settings.EVOLUTION_API_URL, endpoint, phone)
    try:
        response = await _evolution_client.post(
            endpoint,
            json={"number": phone, "text": text},
        )
        response.raise_for_status()
        logger.info("WhatsApp reply sent | phone=%s chars=%d", phone, len(text))
    except httpx.HTTPStatusError as exc:
        logger.error(
            "Evolution API rejected message | phone=%s status=%d body=%s",
            phone,
            exc.response.status_code,
            exc.response.text,
        )
    except httpx.ConnectError as exc:
        logger.error("Evolution API connection refused | url=%s%s error=%s", settings.EVOLUTION_API_URL, endpoint, exc)
    except httpx.TimeoutException as exc:
        logger.error("Evolution API timed out | url=%s%s error=%s", settings.EVOLUTION_API_URL, endpoint, exc)
    except httpx.HTTPError as exc:
        logger.error("Evolution API unreachable | url=%s%s error=%s", settings.EVOLUTION_API_URL, endpoint, exc)


# ---------------------------------------------------------------------------
# Background task — runs AFTER the 200 OK is returned to Evolution API
# ---------------------------------------------------------------------------

async def _process_incoming_message(payload: EvolutionEvent) -> None:
    if payload.event != "messages.upsert":
        return

    data = payload.data
    if data is None or data.key is None:
        return

    # Ignore messages sent by the bot itself to avoid reply loops.
    if data.key.fromMe:
        return

    # remoteJid format: "5491155556789@s.whatsapp.net"
    phone = data.key.remoteJid.split("@")[0]
    patient_text = _extract_text(data.message)
    push_name = data.pushName or "desconocido"

    logger.info(
        "WhatsApp message received | instance=%s phone=%s name=%s text=%r",
        payload.instance,
        phone,
        push_name,
        patient_text,
    )

    if not patient_text:
        logger.warning("Message from %s has no extractable text, skipping.", phone)
        return

    session_id = payload.instance or ""

    # 1. Fetch clinic context and prior history in parallel (before inserting current message
    #    so the current turn is not duplicated in the history window).
    try:
        context, history = await asyncio.gather(
            get_clinic_context(session_id),
            get_history(session_id, phone),
        )
    except Exception as exc:
        logger.error("Context/history fetch failed for %s: %s", phone, exc)
        return

    # 2. Persist the incoming patient message.
    await save_message(session_id, phone, "user", patient_text)

    # 3. Build the LLM payload: system prompt + conversation history + current message.
    system_prompt = build_system_prompt(context)
    messages: list[dict] = [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": patient_text},
    ]

    # 4. First LLM call — with tools enabled so the model can query/book appointments.
    tool_choice = "required" if _has_scheduling_intent(patient_text) else "auto"
    logger.info("[DIAG] tool_choice | phone=%s intent=%s", phone, tool_choice)
    try:
        content, tool_calls = await chat_with_tools(messages, APPOINTMENT_TOOLS, tool_choice)
    except OpenAIError as exc:
        logger.error("AI (tools) failed for %s: %s", phone, exc)
        return

    logger.info("[DIAG] LLM tool_calls | phone=%s called=%s names=%s",
                phone, bool(tool_calls), [tc.function.name for tc in (tool_calls or [])])

    # 5. If the model wants to call a tool, execute it and get the final natural reply.
    if tool_calls:
        messages.append({
            "role": "assistant",
            "content": content,  # may be None when the model only returns tool_calls
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in tool_calls
            ],
        })
        for tc in tool_calls:
            tool_result = await dispatch_tool(tc.function.name, tc.function.arguments, session_id, phone)
            logger.info("Tool executed | name=%s result=%s", tc.function.name, tool_result)
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": tool_result})

        try:
            ai_reply = await chat(messages)
        except OpenAIError as exc:
            logger.error("AI (final) failed for %s: %s", phone, exc)
            return
    else:
        ai_reply = content or ""

    # Print before any HTTP call so the LLM output is always visible even if Evolution API fails.
    print(f"\n{'='*60}")
    print(f"[LLM REPLY] phone={phone} history={len(history)} tools={len(tool_calls or [])}")
    print(f"{ai_reply}")
    print(f"{'='*60}\n")

    # 6. Persist only the final natural-language reply (tool steps are ephemeral).
    await save_message(session_id, phone, "assistant", ai_reply)

    # 7. Send the AI reply back to the patient via WhatsApp.
    instance = payload.instance or _FALLBACK_INSTANCE
    await send_whatsapp_message(phone, ai_reply, instance)


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.post("/evolution", status_code=200)
async def evolution_webhook(
    payload: EvolutionEvent,
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    """
    Receives Evolution API webhook events.
    Returns 200 immediately; the full AI pipeline runs in the background.
    """
    background_tasks.add_task(_process_incoming_message, payload)
    return {"status": "ok"}
