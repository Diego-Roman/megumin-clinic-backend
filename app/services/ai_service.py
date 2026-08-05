import openai
from fastapi import HTTPException, status
from openai import AsyncOpenAI

from app.core.config import settings

# Cliente asíncrono inicializado una sola vez y reutilizado en cada request.
# base_url apunta a OpenRouter, que actúa como proxy hacia los modelos.
_client = AsyncOpenAI(
    api_key=settings.OPENROUTER_API_KEY,
    base_url="https://openrouter.ai/api/v1",
    default_headers={
        "HTTP-Referer": "https://megumin-clinic-os.com",
        "X-Title": "Megumin Clinic OS",
    },
)

_MODEL = "openai/gpt-4o-mini"


async def get_ai_response(clinica_nombre: str, mensaje_paciente: str) -> str:
    """
    Envía el mensaje del paciente al modelo y retorna la respuesta en texto.

    Args:
        clinica_nombre:   Nombre de la clínica (personaliza el system prompt).
        mensaje_paciente: Texto recibido desde WhatsApp o el frontend.

    Returns:
        Texto de respuesta generado por el modelo.

    Raises:
        HTTPException 503: Cuando no se puede conectar con OpenRouter.
        HTTPException 429: Cuando se supera el límite de peticiones.
        HTTPException 500: Para cualquier otro error inesperado de la API.
    """
    system_prompt = (
        f"Eres el recepcionista virtual experto y amable de la clínica '{clinica_nombre}'. "
        "Tu objetivo inicial es saludar al paciente y entender qué necesita."
    )

    try:
        response = await _client.chat.completions.create(
            model=_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": mensaje_paciente},
            ],
        )

        content = response.choices[0].message.content
        if content is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="El modelo no retornó contenido de texto.",
            )

        return content

    except openai.APIConnectionError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"No se pudo conectar con OpenRouter: {e}",
        )
    except openai.AuthenticationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Error de autenticación con OpenRouter. Verifica OPENROUTER_API_KEY.",
        )
    except openai.RateLimitError:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Límite de peticiones a la IA alcanzado. Intenta nuevamente en unos segundos.",
        )
    except openai.APIStatusError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error de la API de IA (HTTP {e.status_code}): {e.message}",
        )
