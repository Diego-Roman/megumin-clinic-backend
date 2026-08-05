import asyncio
import json
import logging
from datetime import date as date_type, datetime, time, timedelta

from app.core.database import supabase

logger = logging.getLogger(__name__)

_TABLE = "whatsapp_citas"
_SLOT_MINUTES = 30
_DAY_START = time(9, 0)
_DAY_END = time(17, 0)

# ---------------------------------------------------------------------------
# Tool schemas — sent to OpenRouter on every WhatsApp message
# ---------------------------------------------------------------------------

APPOINTMENT_TOOLS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "consultar_disponibilidad",
            "description": (
                "Devuelve la lista exacta de horarios libres para una fecha dada. "
                "DEBES llamar a esta función antes de cualquier intento de agendar. "
                "Si el paciente pide una hora específica, primero verifica aquí que esté en la lista de libres. "
                "El horario de atención es de 09:00 a 17:00 en bloques de 30 minutos."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fecha": {
                        "type": "string",
                        "description": "Fecha a consultar en formato YYYY-MM-DD (ej. 2026-08-15).",
                    }
                },
                "required": ["fecha"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "agendar_cita",
            "description": (
                "Registra la cita en el sistema. "
                "SOLO llama a esta función cuando: (1) ya consultaste disponibilidad, "
                "(2) el horario solicitado aparece en la lista de libres, y "
                "(3) el paciente confirmó explícitamente ese horario."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fecha_hora": {
                        "type": "string",
                        "description": "Fecha y hora confirmada en formato ISO 8601 (ej. 2026-08-15T10:30:00).",
                    }
                },
                "required": ["fecha_hora"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

async def consultar_disponibilidad(whatsapp_session_id: str, fecha_str: str) -> str:
    try:
        target_date = date_type.fromisoformat(fecha_str)
    except ValueError:
        return json.dumps({"error": "Formato de fecha inválido. Usa YYYY-MM-DD."})

    # Generate all theoretical 30-min slots within the working day.
    slot_duration = timedelta(minutes=_SLOT_MINUTES)
    all_slots: list[datetime] = []
    cursor = datetime.combine(target_date, _DAY_START)
    end = datetime.combine(target_date, _DAY_END)
    while cursor + slot_duration <= end:
        all_slots.append(cursor)
        cursor += slot_duration

    day_start = datetime.combine(target_date, time.min).isoformat()
    day_end = datetime.combine(target_date, time.max).isoformat()

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .select("fecha_hora")
            .eq("whatsapp_session_id", whatsapp_session_id)
            .neq("estado", "cancelada")
            .gte("fecha_hora", day_start)
            .lte("fecha_hora", day_end)
            .execute(),
        )
        taken: set[str] = set()
        for row in result.data or []:
            dt = datetime.fromisoformat(row["fecha_hora"].replace("Z", "+00:00"))
            taken.add(dt.strftime("%H:%M"))

        available = [s.strftime("%H:%M") for s in all_slots if s.strftime("%H:%M") not in taken]

        if not available:
            return json.dumps({"fecha": fecha_str, "disponibles": [], "mensaje": "No hay horarios disponibles para esa fecha."})
        return json.dumps({"fecha": fecha_str, "disponibles": available})

    except Exception as exc:
        logger.error("consultar_disponibilidad error | session=%s: %s", whatsapp_session_id, exc)
        return json.dumps({"error": "No se pudo consultar la disponibilidad en este momento."})


async def agendar_cita(whatsapp_session_id: str, numero_paciente: str, fecha_hora_str: str) -> str:
    try:
        fecha_hora = datetime.fromisoformat(fecha_hora_str)
    except ValueError:
        return json.dumps({"error": "Formato inválido. Usa ISO 8601 (ej. 2026-08-15T10:30:00)."})

    # Validate the requested slot falls within working hours.
    slot_time = fecha_hora.time().replace(second=0, microsecond=0)
    if not (_DAY_START <= slot_time < _DAY_END):
        return json.dumps({
            "error": "slot_fuera_de_horario",
            "mensaje": f"El horario solicitado está fuera del horario de atención (09:00–17:00). Llama a consultar_disponibilidad para ver opciones libres.",
        })

    loop = asyncio.get_event_loop()
    try:
        # Guard against double-booking: reject if the slot is already taken.
        conflict = await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .select("id")
            .eq("whatsapp_session_id", whatsapp_session_id)
            .eq("fecha_hora", fecha_hora.isoformat())
            .neq("estado", "cancelada")
            .execute(),
        )
        if conflict.data:
            return json.dumps({
                "error": "slot_ocupado",
                "mensaje": "Ese horario acaba de ser reservado. Llama a consultar_disponibilidad para ver los horarios que siguen libres.",
            })

        result = await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .insert({
                "whatsapp_session_id": whatsapp_session_id,
                "numero_paciente": numero_paciente,
                "fecha_hora": fecha_hora.isoformat(),
                "estado": "programada",
            })
            .execute(),
        )
        if result.data:
            return json.dumps({
                "exito": True,
                "cita_id": result.data[0]["id"],
                "fecha_hora_formateada": fecha_hora.strftime("%d/%m/%Y a las %H:%M hs"),
                "estado": "programada",
            })
        return json.dumps({"error": "No se pudo registrar la cita."})

    except Exception as exc:
        logger.error("agendar_cita error | session=%s phone=%s: %s", whatsapp_session_id, numero_paciente, exc)
        return json.dumps({"error": "Ocurrió un error al registrar la cita."})


# ---------------------------------------------------------------------------
# Dispatcher — routes tool_call from OpenRouter to the correct function
# ---------------------------------------------------------------------------

async def dispatch_tool(
    tool_name: str,
    arguments_json: str,
    whatsapp_session_id: str,
    numero_paciente: str,
) -> str:
    try:
        args = json.loads(arguments_json)
    except json.JSONDecodeError:
        return json.dumps({"error": "Argumentos mal formados."})

    if tool_name == "consultar_disponibilidad":
        return await consultar_disponibilidad(whatsapp_session_id, args.get("fecha", ""))
    if tool_name == "agendar_cita":
        return await agendar_cita(whatsapp_session_id, numero_paciente, args.get("fecha_hora", ""))

    return json.dumps({"error": f"Herramienta desconocida: {tool_name}"})
