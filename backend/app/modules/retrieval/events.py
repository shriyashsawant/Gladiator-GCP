"""Eventarc calls this when a file in the bucket's `sops/` folder changes."""

from fastapi import APIRouter, Header
from pydantic import BaseModel

from app.core.settings import get_settings
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.retrieval import audit

router = APIRouter(prefix="/api/events", tags=["events"])


class StorageObject(BaseModel):
    bucket: str
    name: str


def verify_caller(authorization: str) -> None:
    """Only the Eventarc service account, with a token Google signed for this URL."""
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token

    settings = get_settings()
    refused = AppError(ErrorCode.UNAUTHENTICATED, "Not an accepted event sender.", 401)
    if not (settings.events_audience and settings.events_service_account):
        raise refused
    try:
        claims = id_token.verify_oauth2_token(  # type: ignore[no-untyped-call]
            authorization.removeprefix("Bearer "), Request(), settings.events_audience
        )
    except ValueError:
        raise refused from None
    sender = claims.get("email"), claims.get("email_verified")
    if sender != (settings.events_service_account, True):
        raise refused


@router.post("/sops", status_code=202)
def sop_changed(
    event: StorageObject, authorization: str = Header(default=""),
    ce_id: str | None = Header(default=None, alias="ce-id"),
) -> None:
    verify_caller(authorization)
    if event.bucket == get_settings().bucket and event.name.startswith("sops/"):
        if not ce_id:
            raise AppError(ErrorCode.INVALID_INPUT, "Event ID is required.", 400)
        audit.reindex(actor_id="system", automatic=True, event_id=ce_id)
