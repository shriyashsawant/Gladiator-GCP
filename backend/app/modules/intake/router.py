"""Addresses that bring in a typed email, an .eml file or an extra document."""

from fastapi import APIRouter, Depends, File, Request, UploadFile

from app.core.identity import Role, User, require
from app.modules.cases.schemas import Case, NewCase
from app.modules.intake import documents, eml, file_checks, service

router = APIRouter(prefix="/api/cases", tags=["intake"])


@router.post("", response_model=Case, status_code=201)
def create_case(
    new: NewCase, request: Request, user: User = Depends(require(Role.AGENT, Role.OFFICER))
) -> Case:
    case = service.create_case(new, user=user)
    request.state.case_id = case.case_id  # for the log line
    return case


@router.post("/{case_id}/documents", status_code=201)
def upload_document(
    case_id: str,
    file: UploadFile = File(),
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> None:
    data = file.file.read(file_checks.MAX_BYTES + 1)
    documents.add_document(case_id, user, file.filename or "", data)


@router.post("/eml", response_model=Case, status_code=201)
def upload_email(
    request: Request,
    file: UploadFile = File(),
    user: User = Depends(require(Role.AGENT, Role.OFFICER)),
) -> Case:
    data = file.file.read(file_checks.MAX_BYTES + 1)
    case = eml.create_from_eml(file.filename or "", data, user)
    request.state.case_id = case.case_id  # for the log line
    return case
