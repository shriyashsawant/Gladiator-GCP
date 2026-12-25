from fastapi import APIRouter, Depends, File, UploadFile

from app.core.identity import Role, User, require
from app.errors.domain import not_built
from app.modules.cases.schemas import Case, NewCase
from app.modules.intake import service

router = APIRouter(prefix="/api/cases", tags=["intake"])


@router.post("", response_model=Case, status_code=201)
def create_case(new: NewCase, user: User = Depends(require(Role.AGENT, Role.OFFICER))) -> Case:
    return service.create_case(new)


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
