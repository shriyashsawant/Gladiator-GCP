from collections.abc import Callable, Coroutine

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from app.core.identity import Role, User, require
from app.errors.codes import ErrorCode
from app.errors.domain import AppError, not_built
from app.modules.cases.schemas import Case, NewCase
from app.modules.intake import service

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
    return service.create_case(new)


router.add_api_route(
    "", create_case, methods=["POST"], response_model=Case, status_code=201,
    route_class_override=CaseSubmissionRoute,
)


@router.post("/{case_id}/documents", status_code=201)
def upload_document(
    case_id: str,
    file: UploadFile = File(),
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> None:
    raise not_built("EDM-02")


@router.post("/eml", response_model=Case, status_code=201)
def upload_email(
    file: UploadFile = File(), user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> Case:
    raise not_built("EDM-02")
