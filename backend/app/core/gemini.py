"""Gemini connection, safety settings and strict JSON responses."""

from functools import lru_cache
from typing import Any

from langchain_core.exceptions import (
    ContextOverflowError,
    ModelConnectionError,
    ModelError,
    ModelRateLimitError,
    ModelRefusalError,
    ModelTimeoutError,
)
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI, HarmBlockThreshold, HarmCategory
from pydantic import BaseModel, ValidationError

from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError, ReviewRequired
from app.errors.temporary import is_temporary

SAFETY = {
    category: HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE
    for category in (
        HarmCategory.HARM_CATEGORY_HARASSMENT,
        HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
        HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
    )
}


def _parse(message: AIMessage, schema: type[BaseModel]) -> BaseModel:
    metadata = message.response_metadata
    feedback = metadata.get("prompt_feedback") or {}
    blocked = feedback.get("block_reason") not in (None, 0, "BLOCKED_REASON_UNSPECIFIED")
    if (
        blocked or metadata.get("finish_reason") != "STOP"
        or any(rating.get("blocked") for rating in metadata.get("safety_ratings", []))
        or message.tool_calls or message.invalid_tool_calls
    ):
        raise ReviewRequired
    # Parse strictly. A partial JSON response must never be repaired into a decision.
    try:
        return schema.model_validate_json(message.text, strict=True, extra="forbid")
    except ValidationError:
        raise ReviewRequired from None


def _client(schema: type[BaseModel], *, vertex: bool) -> Runnable[Any, Any]:
    settings = get_settings()
    model = ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        vertexai=vertex,
        project=settings.gcp_project_id if vertex else None,
        location=settings.gemini_location if vertex else None,
        google_api_key=None if vertex else settings.gemini_api_key,
        safety_settings=SAFETY,
        max_output_tokens=4096,
        max_retries=0,
    )
    request = model.bind(
        response_mime_type="application/json", response_json_schema=schema.model_json_schema()
    )
    return request | RunnableLambda(lambda message: _parse(message, schema))


@lru_cache
def structured(schema: type[BaseModel]) -> Runnable[Any, Any]:
    """Only local synthetic demos can use the free API. The graph owns retries."""
    settings = get_settings()
    if settings.app_env != "local" or not settings.gemini_api_key:
        return _client(schema, vertex=True)

    free = _client(schema, vertex=False)
    if not settings.gcp_project_id:
        return free
    outages = (
        TimeoutError, ConnectionError, ModelConnectionError, ModelTimeoutError, ModelRateLimitError
    )
    return _client(schema, vertex=True).with_fallbacks([free], exceptions_to_handle=outages)


def generate(schema: type[BaseModel], prompt: str, data: str) -> BaseModel:
    """Keep instructions separate from the evidence. Hide any provider error details."""
    messages = [("system", prompt), ("human", data)]
    try:
        answer: BaseModel = structured(schema).invoke(messages)
        return answer
    except ReviewRequired:
        raise
    except (ContextOverflowError, ModelRefusalError, ValidationError):
        raise ReviewRequired from None
    except Exception as error:
        retry = error.is_retryable if isinstance(error, ModelError) else is_temporary(error)
        raise AppError(
            ErrorCode.MODEL_UNAVAILABLE, "The classification service is unavailable.", 503, retry
        ) from None
