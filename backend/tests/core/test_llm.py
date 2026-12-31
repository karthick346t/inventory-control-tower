import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_groq import ChatGroq
from langchain_openai import AzureChatOpenAI
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.llm import AIUnavailable, create_llm, invoke_llm


def configuration(**overrides: object) -> Settings:
    values = settings.model_dump()
    values.update(
        ai_enabled=True, ai_provider="groq", ai_model="openai/gpt-oss-20b",
        groq_api_key="", azure_openai_api_key="", azure_openai_endpoint="",
        azure_openai_deployment="", azure_openai_api_version="",
        ai_timeout_seconds=3, ai_max_output_tokens=128,
    )
    return Settings(_env_file=None, **(values | overrides))


def test_disabled_without_credentials() -> None:
    config = configuration(ai_enabled=False)
    with pytest.raises(AIUnavailable, match="disabled"):
        create_llm(config)


@pytest.mark.parametrize("options", [
    {}, {"ai_provider": "azure"}, {"ai_provider": "other"},
    {"ai_provider": "azure", "azure_openai_endpoint": "http://example.invalid",
     "azure_openai_api_key": "fixture", "azure_openai_deployment": "demo",
     "azure_openai_api_version": "2024-10-21"},
    {"groq_api_key": "fixture", "ai_timeout_seconds": 0},
    {"groq_api_key": "fixture", "ai_max_output_tokens": -1},
])
def test_reject_invalid_configuration(options: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        configuration(**options)


def test_groq_without_azure_settings() -> None:
    model = create_llm(configuration(groq_api_key="fixture"))
    assert isinstance(model, ChatGroq)
    assert model.model_name == "openai/gpt-oss-20b"
    assert (model.request_timeout, model.max_tokens, model.max_retries) == (3, 128, 0)


def test_azure_without_groq_settings() -> None:
    model = create_llm(configuration(
        ai_provider="azure", ai_model="test-model", azure_openai_api_key="fixture",
        azure_openai_endpoint="https://example.invalid", azure_openai_deployment="test-deployment",
        azure_openai_api_version="2024-10-21",
    ))
    assert isinstance(model, AzureChatOpenAI)
    assert (model.deployment_name, model.model_name) == ("test-deployment", "test-model")
    assert (model.request_timeout, model.max_tokens, model.max_retries) == (3, 128, 0)


@pytest.mark.anyio
async def test_inference_errors_and_deadline() -> None:
    config = configuration(groq_api_key="fixture", ai_timeout_seconds=0.05)
    messages = [HumanMessage(content="Synthetic input")]
    with patch("app.core.llm.create_llm") as factory:
        invoke = AsyncMock(return_value=AIMessage(content="Synthetic reply"))
        factory.return_value.ainvoke = invoke
        assert (await invoke_llm(messages, config)).content == "Synthetic reply"
        invoke.assert_awaited_once_with(messages)
        invoke.side_effect = RuntimeError("private diagnostic")
        with pytest.raises(AIUnavailable, match="^AI provider unavailable[.]$"):
            await invoke_llm(messages, config)

        async def slow_reply(*args: object) -> None:
            await asyncio.sleep(1)

        invoke.side_effect = slow_reply
        with pytest.raises(AIUnavailable, match="timed out"):
            await invoke_llm(messages, config)
