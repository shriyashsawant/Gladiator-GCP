from collections.abc import Callable, Coroutine

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.types import Message

from app.core.identity import Role, User, require
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases.schemas import Case, NewCase
from app.modules.intake import service, uploads
from app.modules.intake.limits import MAX_BYTES, invalid_file

router = APIRouter(prefix="/api/cases", tags=["intake"])


class CaseSubmissionRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[object, object, Response]]:
        handle = super().get_route_handler()

        async def handle_submission(request: Request) -> Response:
            try:
                return await handle(request)
            except RequestValidationError:
                # FastAPI validation errors can carry the submitted email.
                message = "Enter a valid sender, subject and body."
                raise AppError(ErrorCode.INVALID_INPUT, message, 422) from None

        return handle_submission


def create_case(new: NewCase, user: User = Depends(require(Role.AGENT, Role.OFFICER))) -> Case:
    return service.create_case(new, user=user)


router.add_api_route(
    "", create_case, methods=["POST"], response_model=Case, status_code=201,
    route_class_override=CaseSubmissionRoute,
)


class BoundedUploadRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[object, object, Response]]:
        handle = super().get_route_handler()

        async def handle_upload(request: Request) -> Response:
            total = 0

            async def receive() -> Message:
                nonlocal total
                message = await request.receive()
                total += len(message.get("body", b""))
                if total > MAX_BYTES + 64 * 1024:
                    raise HTTPException(413, "The upload exceeds file limits.")
                return message

            try:
                return await handle(Request(request.scope, receive))
            except RequestValidationError:
                raise invalid_file() from None

        return handle_upload


def upload_document(
    case_id: str,
    file: UploadFile = File(),
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> None:
    uploads.upload_document(case_id, user, file.filename, file.content_type, file.file)


def upload_email(
    file: UploadFile = File(), user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> Case:
    return uploads.upload_email(user, file.filename, file.content_type, file.file)


router.add_api_route(
    "/{case_id}/documents", upload_document, methods=["POST"], status_code=201,
    route_class_override=BoundedUploadRoute,
)
router.add_api_route(
    "/eml", upload_email, methods=["POST"], status_code=201, response_model=Case,
    route_class_override=BoundedUploadRoute,
)
