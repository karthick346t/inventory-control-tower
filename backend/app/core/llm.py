import asyncio

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage

from app.core.config import Settings, settings


class AIUnavailable(RuntimeError):
    """Safe failure message without provider diagnostics or prompt content."""


class AITimeout(AIUnavailable):
    """The provider exceeded its request deadline."""


def create_llm(config: Settings = settings) -> BaseChatModel:
    if not config.ai_enabled:
        raise AIUnavailable("AI is disabled.")

    if config.ai_provider == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=config.ai_model,
            api_key=config.groq_api_key,
            timeout=config.ai_timeout_seconds,
            max_tokens=config.ai_max_output_tokens,
            max_retries=0,
        )

    from langchain_openai import AzureChatOpenAI

    return AzureChatOpenAI(
        model=config.ai_model,
        azure_endpoint=config.azure_openai_endpoint,
        azure_deployment=config.azure_openai_deployment,
        api_version=config.azure_openai_api_version,
        api_key=config.azure_openai_api_key,
        timeout=config.ai_timeout_seconds,
        max_completion_tokens=config.ai_max_output_tokens,
        max_retries=0,
    )


async def invoke_llm(messages: list[BaseMessage], config: Settings = settings) -> AIMessage:
    """Call only after closing the database transaction that prepared the messages."""
    try:
        model = create_llm(config)
        async with asyncio.timeout(config.ai_timeout_seconds):
            return await model.ainvoke(messages)
    except AIUnavailable:
        raise
    except TimeoutError:
        raise AITimeout("AI request timed out.") from None
    except Exception:
        # Provider errors can include request bodies. Never forward them to callers.
        raise AIUnavailable("AI provider unavailable.") from None
