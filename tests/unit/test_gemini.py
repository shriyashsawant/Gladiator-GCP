"""Gemini adapter tests with synthetic responses and no network calls."""

from collections.abc import Iterator
from unittest.mock import Mock

import pytest
from google.genai import types
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.core import gemini
from app.core.settings import get_settings
from app.errors.domain import ReviewRequired
from app.modules.triage.schemas import Answer, Category, Priority

SAFE = Answer(
    category=Category.GENERAL_QUERY, dispute_type=None, priority=Priority.LOW, entities=[],
    missing_facts=[], summary="Customer asks about delivery.", confidence=0.99, uncertain=False,
)


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("GCP_PROJECT_ID", "demo")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic")
    monkeypatch.setenv("APP_ENV", "local")
    get_settings.cache_clear()
    gemini.structured.cache_clear()
    yield
    get_settings.cache_clear()
    gemini.structured.cache_clear()


def test_real_langchain_adapter_with_fake_transport(
    demo: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GCP_PROJECT_ID", "")
    part = types.Part(text=SAFE.model_dump_json())
    candidate = types.Candidate(
        content=types.Content(role="model", parts=[part]), finish_reason="STOP"
    )
    send = Mock(return_value=types.GenerateContentResponse(candidates=[candidate]))
    monkeypatch.setattr("google.genai.models.Models.generate_content", send)
    assert gemini.structured(Answer).invoke("test") == SAFE
    config = send.call_args.kwargs["config"]
    assert config.max_output_tokens == 4096 and config.response_json_schema
    assert len(config.safety_settings) == 4
    assert all(s.threshold == "BLOCK_MEDIUM_AND_ABOVE" for s in config.safety_settings)


@pytest.mark.parametrize("env", ["prod", "staging"])
def test_deployed_environments_use_vertex_only(
    demo: None, monkeypatch: pytest.MonkeyPatch, env: str
) -> None:
    monkeypatch.setenv("APP_ENV", env)
    factory = Mock()
    factory.return_value.bind.return_value = RunnableLambda(lambda _: None)
    monkeypatch.setattr(gemini, "ChatGoogleGenerativeAI", factory)
    gemini.structured(Answer)
    factory.assert_called_once()
    assert factory.call_args.kwargs["vertexai"] and not factory.call_args.kwargs["google_api_key"]


@pytest.mark.parametrize("reason, content", [
    ("SAFETY", SAFE.model_dump_json()), ("MAX_TOKENS", SAFE.model_dump_json()),
    ("STOP", SAFE.model_dump_json()[:-1]), ("STOP", '{"secret":"private-text"}'),
    ("STOP", SAFE.model_dump_json()[:-1] + ',"action":"pay"}'),
])
def test_no_fallback_on_refusal_or_malformed_output(
    demo: None, monkeypatch: pytest.MonkeyPatch, reason: str, content: str
) -> None:
    calls = []

    def client(*, vertexai: bool, **_: object) -> Mock:
        def send(_: str) -> AIMessage:
            calls.append(vertexai)
            return AIMessage(content=content, response_metadata={"finish_reason": reason})

        return Mock(bind=Mock(return_value=RunnableLambda(send)))

    monkeypatch.setattr(gemini, "ChatGoogleGenerativeAI", client)
    with pytest.raises(ReviewRequired) as exc:
        gemini.structured(Answer).invoke("test")
    assert calls == [True] and "private-text" not in str(exc.value)


def test_local_timeout_can_use_demo_key(demo: None, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def client(*, vertexai: bool, **_: object) -> Mock:
        def send(_: str) -> AIMessage:
            calls.append(vertexai)
            if vertexai:
                raise TimeoutError
            return AIMessage(
                content=SAFE.model_dump_json(), response_metadata={"finish_reason": "STOP"}
            )

        return Mock(bind=Mock(return_value=RunnableLambda(send)))

    monkeypatch.setattr(gemini, "ChatGoogleGenerativeAI", client)
    assert gemini.structured(Answer).invoke("test") == SAFE
    assert calls == [True, False]


@pytest.mark.parametrize("feedback", [
    {"prompt_feedback": {"block_reason": "SAFETY"}},
    {"safety_ratings": [{"blocked": True}]},
])
def test_blocked_metadata_wins_over_valid_json(feedback: dict) -> None:
    metadata = {"finish_reason": "STOP", **feedback}
    with pytest.raises(ReviewRequired):
        gemini._parse(AIMessage(content=SAFE.model_dump_json(), response_metadata=metadata), Answer)
