from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessageToolCall

from app.core.config import settings

_client = AsyncOpenAI(
    api_key=settings.OPENROUTER_API_KEY,
    base_url="https://openrouter.ai/api/v1",
)

_MODEL = "openai/gpt-4o-mini"


async def chat(messages: list[dict]) -> str:
    """Simple chat — returns the text reply."""
    response = await _client.chat.completions.create(
        model=_MODEL,
        messages=messages,
    )
    return response.choices[0].message.content or ""


async def chat_with_tools(
    messages: list[dict],
    tools: list[dict],
) -> tuple[str | None, list[ChatCompletionMessageToolCall] | None]:
    """Chat with tool calling. Returns (text_content, tool_calls); either may be None."""
    response = await _client.chat.completions.create(
        model=_MODEL,
        messages=messages,
        tools=tools,
        tool_choice="auto",
    )
    choice = response.choices[0]
    return choice.message.content, choice.message.tool_calls
