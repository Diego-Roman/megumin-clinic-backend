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
    tool_choice: str | dict = "auto",
) -> tuple[str | None, list[ChatCompletionMessageToolCall] | None]:
    """
    Chat with tool calling. Returns (text_content, tool_calls); either may be None.

    tool_choice values:
      "auto"     — model decides (safe for any message, may skip tools)
      "required" — model MUST call at least one tool (use when scheduling intent detected)
    """
    response = await _client.chat.completions.create(
        model=_MODEL,
        messages=messages,
        tools=tools,
        tool_choice=tool_choice,
    )
    choice = response.choices[0]
    return choice.message.content, choice.message.tool_calls
