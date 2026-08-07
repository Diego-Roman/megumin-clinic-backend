import asyncio
import json
import logging
from datetime import date as date_type, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.database import supabase

_CLINIC_TZ = ZoneInfo("America/Caracas")


def _now_local() -> datetime:
    """Current datetime in the clinic's local timezone, as a naive datetime for Supabase comparisons."""
    return datetime.now(tz=_CLINIC_TZ).replace(tzinfo=None)

logger = logging.getLogger(__name__)

_TABLE = "whatsapp_citas"

# Monday=0 … Sunday=6 → day name used in doctores.dias_laborables
_DAY_NAMES = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]

# ---------------------------------------------------------------------------
# Tool schemas — sent to OpenRouter on every WhatsApp message
# ---------------------------------------------------------------------------

APPOINTMENT_TOOLS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "consultar_disponibilidad",
            "description": (
                "Devuelve los horarios libres para una fecha, calculados en tiempo real "
                "según los turnos reales de los doctores de la clínica. "
                "DEBES llamar a esta función antes de cualquier intento de agendar. "
                "Si el paciente prefiere una especialidad en particular, pásala como parámetro "
                "para filtrar solo los doctores de esa área."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fecha": {
                        "type": "string",
                        "description": "Fecha a consultar en formato YYYY-MM-DD (ej. 2026-08-15).",
                    },
                    "especialidad": {
                        "type": "string",
                        "description": (
                            "Nombre de la especialidad a filtrar (ej. 'cardiología', 'pediatría'). "
                            "Omitir para mostrar disponibilidad de todos los doctores activos."
                        ),
                    },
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
                "Registra la cita y asigna automáticamente el doctor disponible. "
                "SOLO llamar cuando: (1) ya consultaste disponibilidad, "
                "(2) el horario aparece en la lista de libres, y "
                "(3) el paciente confirmó ese horario explícitamente."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fecha_hora": {
                        "type": "string",
                        "description": "Fecha y hora confirmada en formato ISO 8601 (ej. 2026-08-15T10:30:00).",
                    },
                    "especialidad": {
                        "type": "string",
                        "description": (
                            "Especialidad preferida por el paciente. Si se indica, se intentará asignar "
                            "un doctor de esa especialidad. Si no hay disponibilidad específica, "
                            "se asigna el primer doctor libre de cualquier especialidad."
                        ),
                    },
                },
                "required": ["fecha_hora"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancelar_cita",
            "description": (
                "Cancela la próxima cita programada del paciente en esta clínica. "
                "DEBES llamar a esta función siempre que el paciente pida cancelar — "
                "nunca confirmes una cancelación sin haberla ejecutado realmente."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

async def _get_doctor_schedules(
    whatsapp_session_id: str,
    especialidad: str | None = None,
) -> list[dict]:
    """
    Returns enriched schedule dicts for all active doctors in the clinic.
    Each dict includes: id, nombre_completo, hora_inicio_jornada,
    hora_fin_jornada, duracion_consulta_minutos, dias_laborables, especialidad_nombre.
    Optionally filters by specialty name (case-insensitive substring match).
    """
    loop = asyncio.get_event_loop()
    try:
        clinic_result = await loop.run_in_executor(
            None,
            lambda: supabase.table("clinicas")
            .select("id")
            .eq("whatsapp_session_id", whatsapp_session_id)
            .limit(1)
            .execute(),
        )
        if not clinic_result.data:
            logger.warning("No clinic found for session=%s", whatsapp_session_id)
            return []

        clinica_id = clinic_result.data[0]["id"]
        logger.info("[DIAG] clinic found | session=%s clinica_id=%s", whatsapp_session_id, clinica_id)

        doctors_result = await loop.run_in_executor(
            None,
            lambda: supabase.table("doctores")
            .select("id, nombre_completo, hora_inicio_jornada, hora_fin_jornada, "
                    "duracion_consulta_minutos, dias_laborables, especialidad_id")
            .eq("clinica_id", clinica_id)
            .eq("activo", True)
            .execute(),
        )
        doctors = doctors_result.data or []
        logger.info("[DIAG] doctors raw | session=%s count=%d", whatsapp_session_id, len(doctors))

        # Fetch specialty names in a single query for all unique especialidad_ids.
        esp_ids = list({d["especialidad_id"] for d in doctors if d.get("especialidad_id")})
        esp_map: dict[str, str] = {}
        if esp_ids:
            esp_result = await loop.run_in_executor(
                None,
                lambda: supabase.table("especialidades")
                .select("id, nombre")
                .in_("id", esp_ids)
                .execute(),
            )
            esp_map = {e["id"]: e["nombre"] for e in (esp_result.data or [])}

        for doc in doctors:
            doc["especialidad_nombre"] = esp_map.get(doc.get("especialidad_id", ""), "")

        # Optional specialty filter (case-insensitive substring).
        if especialidad:
            term = especialidad.lower()
            doctors = [d for d in doctors if term in d["especialidad_nombre"].lower()]
            logger.info("[DIAG] filtered by specialty=%s remaining=%d", especialidad, len(doctors))

        return doctors

    except Exception as exc:
        logger.error("_get_doctor_schedules error | session=%s: %s", whatsapp_session_id, exc)
        return []


def _build_coverage_map(
    doctors: list[dict],
    target_date: date_type,
) -> dict[str, list[dict]]:
    """
    Returns {HH:MM: [doctor_info, ...]} for every slot covered by at least one doctor
    who works on target_date's weekday.

    doctor_info keys: doctor_id, nombre, especialidad.
    """
    day_name = _DAY_NAMES[target_date.weekday()]
    coverage: dict[str, list[dict]] = {}

    for doc in doctors:
        try:
            dias = doc.get("dias_laborables") or []
            if day_name not in dias:
                continue  # Doctor doesn't work this weekday

            start = time.fromisoformat(str(doc["hora_inicio_jornada"]))
            end = time.fromisoformat(str(doc["hora_fin_jornada"]))
            duration = timedelta(minutes=int(doc["duracion_consulta_minutos"]))
            doctor_info = {
                "doctor_id": str(doc["id"]),
                "nombre": doc.get("nombre_completo", ""),
                "especialidad": doc.get("especialidad_nombre", ""),
            }
        except (KeyError, ValueError, TypeError):
            logger.warning("Skipping doctor with incomplete schedule: %s", doc)
            continue

        cursor = datetime.combine(target_date, start)
        day_end = datetime.combine(target_date, end)
        while cursor + duration <= day_end:
            key = cursor.strftime("%H:%M")
            coverage.setdefault(key, []).append(doctor_info)
            cursor += duration

    return coverage


async def _get_booked_doctor_ids(
    whatsapp_session_id: str,
    target_date: date_type,
) -> dict[str, set[str]]:
    """
    Returns {HH:MM: {doctor_id, ...}} of non-cancelled bookings for the given date.
    Slots with no doctor_id assigned (legacy rows) are tracked under the empty string key.
    """
    loop = asyncio.get_event_loop()
    day_start = datetime.combine(target_date, time.min).isoformat()
    day_end = datetime.combine(target_date, time.max).isoformat()
    try:
        result = await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .select("fecha_hora, doctor_id")
            .eq("whatsapp_session_id", whatsapp_session_id)
            .neq("estado", "cancelada")
            .gte("fecha_hora", day_start)
            .lte("fecha_hora", day_end)
            .execute(),
        )
        booked: dict[str, set[str]] = {}
        for row in result.data or []:
            dt = datetime.fromisoformat(row["fecha_hora"].replace("Z", "+00:00"))
            key = dt.strftime("%H:%M")
            booked.setdefault(key, set()).add(str(row.get("doctor_id") or ""))
        return booked

    except Exception as exc:
        logger.error("_get_booked_doctor_ids error | session=%s: %s", whatsapp_session_id, exc)
        return {}


def _free_doctors_for_slot(
    slot: str,
    coverage: dict[str, list[dict]],
    booked: dict[str, set[str]],
) -> list[dict]:
    """Returns the subset of doctors covering `slot` who have no booking there yet."""
    booked_ids = booked.get(slot, set())
    return [d for d in coverage.get(slot, []) if d["doctor_id"] not in booked_ids]


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

async def consultar_disponibilidad(
    whatsapp_session_id: str,
    fecha_str: str,
    especialidad: str | None = None,
) -> str:
    try:
        target_date = date_type.fromisoformat(fecha_str)
    except ValueError:
        return json.dumps({"error": "Formato de fecha inválido. Usa YYYY-MM-DD."})

    doctors, booked = await asyncio.gather(
        _get_doctor_schedules(whatsapp_session_id, especialidad),
        _get_booked_doctor_ids(whatsapp_session_id, target_date),
    )

    if not doctors:
        msg = (
            f"No hay doctores activos de {especialidad} para esta fecha."
            if especialidad
            else "No se encontraron doctores activos para esta clínica."
        )
        return json.dumps({"error": msg})

    coverage = _build_coverage_map(doctors, target_date)
    logger.info("[DIAG] coverage | session=%s date=%s slots=%s", whatsapp_session_id, fecha_str, list(coverage.keys()))

    available = sorted(
        slot for slot in coverage
        if _free_doctors_for_slot(slot, coverage, booked)
    )
    logger.info("[DIAG] available | session=%s date=%s slots=%s", whatsapp_session_id, fecha_str, available)

    if not available:
        return json.dumps({
            "fecha": fecha_str,
            "disponibles": [],
            "mensaje": "No hay horarios disponibles para esa fecha.",
        })
    return json.dumps({"fecha": fecha_str, "disponibles": available})


async def agendar_cita(
    whatsapp_session_id: str,
    numero_paciente: str,
    fecha_hora_str: str,
    especialidad: str | None = None,
) -> str:
    try:
        fecha_hora = datetime.fromisoformat(fecha_hora_str)
    except ValueError:
        return json.dumps({"error": "Formato inválido. Usa ISO 8601 (ej. 2026-08-15T10:30:00)."})

    # Anti-spam guard: reject if the patient already has 1 active upcoming appointment.
    loop = asyncio.get_event_loop()
    try:
        active_check = await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .select("id", count="exact")
            .eq("whatsapp_session_id", whatsapp_session_id)
            .eq("numero_paciente", numero_paciente)
            .eq("estado", "programada")
            .gte("fecha_hora", _now_local().isoformat())
            .execute(),
        )
        if (active_check.count or 0) >= 1:
            logger.info(
                "Booking blocked — active limit reached | session=%s phone=%s",
                whatsapp_session_id, numero_paciente,
            )
            return json.dumps({
                "error": "limite_citas_activas",
                "mensaje": (
                    "El paciente ya tiene una cita programada próxima. "
                    "No se puede agendar otra hasta cancelar la existente."
                ),
            })
    except Exception as exc:
        logger.error(
            "Active-appointment check error | session=%s phone=%s: %s",
            whatsapp_session_id, numero_paciente, exc,
        )

    target_date = fecha_hora.date()
    slot_key = fecha_hora.strftime("%H:%M")

    # Re-validate at booking time to close race conditions.
    doctors, booked = await asyncio.gather(
        _get_doctor_schedules(whatsapp_session_id, especialidad),
        _get_booked_doctor_ids(whatsapp_session_id, target_date),
    )
    coverage = _build_coverage_map(doctors, target_date)

    if slot_key not in coverage:
        return json.dumps({
            "error": "slot_fuera_de_agenda",
            "mensaje": (
                "Ese horario no corresponde a ningún turno de la clínica. "
                "Llama a consultar_disponibilidad para ver las opciones reales."
            ),
        })

    free_docs = _free_doctors_for_slot(slot_key, coverage, booked)

    # If specialty filter yielded nothing free, fall back to any free doctor.
    if not free_docs and especialidad:
        all_doctors = await _get_doctor_schedules(whatsapp_session_id, None)
        all_coverage = _build_coverage_map(all_doctors, target_date)
        free_docs = _free_doctors_for_slot(slot_key, all_coverage, booked)

    if not free_docs:
        return json.dumps({
            "error": "slot_ocupado",
            "mensaje": (
                "Ese horario acaba de ser reservado. "
                "Llama a consultar_disponibilidad para ver los horarios que siguen libres."
            ),
        })

    assigned = free_docs[0]

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .insert({
                "whatsapp_session_id": whatsapp_session_id,
                "numero_paciente": numero_paciente,
                "fecha_hora": fecha_hora.isoformat(),
                "doctor_id": assigned["doctor_id"],
                "estado": "programada",
            })
            .execute(),
        )
        if result.data:
            return json.dumps({
                "exito": True,
                "cita_id": result.data[0]["id"],
                "doctor_asignado": assigned["nombre"],
                "especialidad": assigned["especialidad"],
                "fecha_hora_formateada": fecha_hora.strftime("%d/%m/%Y a las %H:%M hs"),
                "estado": "programada",
            })
        return json.dumps({"error": "No se pudo registrar la cita."})

    except Exception as exc:
        logger.error(
            "agendar_cita insert error | session=%s phone=%s: %s",
            whatsapp_session_id, numero_paciente, exc,
        )
        return json.dumps({"error": "Ocurrió un error al registrar la cita."})


async def cancelar_cita(whatsapp_session_id: str, numero_paciente: str) -> str:
    """
    Finds the next upcoming 'programada' appointment for this patient+clinic
    and marks it as 'cancelada'.
    """
    loop = asyncio.get_event_loop()
    try:
        now_iso = _now_local().isoformat()
        result = await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .select("id, fecha_hora, doctor_id")
            .eq("whatsapp_session_id", whatsapp_session_id)
            .eq("numero_paciente", numero_paciente)
            .eq("estado", "programada")
            .gte("fecha_hora", now_iso)
            .order("fecha_hora", desc=False)
            .limit(1)
            .execute(),
        )

        if not result.data:
            return json.dumps({
                "error": "sin_cita_activa",
                "mensaje": "No encontré ninguna cita programada próxima para este número.",
            })

        cita = result.data[0]
        cita_id = cita["id"]
        fecha_hora = datetime.fromisoformat(cita["fecha_hora"].replace("Z", "+00:00"))

        await loop.run_in_executor(
            None,
            lambda: supabase.table(_TABLE)
            .update({"estado": "cancelada"})
            .eq("id", cita_id)
            .execute(),
        )

        logger.info("Cita cancelada | id=%s phone=%s session=%s", cita_id, numero_paciente, whatsapp_session_id)
        return json.dumps({
            "exito": True,
            "cita_id": cita_id,
            "fecha_hora_cancelada": fecha_hora.strftime("%d/%m/%Y a las %H:%M hs"),
        })

    except Exception as exc:
        logger.error("cancelar_cita error | session=%s phone=%s: %s", whatsapp_session_id, numero_paciente, exc)
        return json.dumps({"error": "Ocurrió un error al intentar cancelar la cita."})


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

    especialidad: str | None = args.get("especialidad") or None

    if tool_name == "consultar_disponibilidad":
        return await consultar_disponibilidad(
            whatsapp_session_id, args.get("fecha", ""), especialidad
        )
    if tool_name == "agendar_cita":
        return await agendar_cita(
            whatsapp_session_id, numero_paciente, args.get("fecha_hora", ""), especialidad
        )
    if tool_name == "cancelar_cita":
        return await cancelar_cita(whatsapp_session_id, numero_paciente)

    return json.dumps({"error": f"Herramienta desconocida: {tool_name}"})
