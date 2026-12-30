"""A file added to a case that already exists."""

from app.core.identity import Role, User
from app.core.masking import mask
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.modules.cases import files
from app.modules.cases.schemas import DECIDED
from app.modules.cases.service import find, require_viewer
from app.modules.intake.file_checks import check_size, is_allowed, stored_name
from app.modules.workflow import service as workflow


def add_document(case_id: str, user: User, name: str, data: bytes) -> None:
    check_size(data)
    if not is_allowed(name, data):
        message = "Only PDF, DOCX, text and image files are accepted."
        raise AppError(ErrorCode.INVALID_INPUT, message, 422)

    case = find(case_id)
    require_viewer(case, user)
    # A new file restarts the reading, so it must not undo work the officer is doing.
    if user.role is Role.AGENT and case.get("assigned_to"):
        raise AppError(ErrorCode.FORBIDDEN, "This case is with the dispute officer.", 403)
    if case["status"] in DECIDED:
        raise AppError(ErrorCode.ALREADY_PROCESSED, "A decided case takes no new files.", 409)

    stored = stored_name(name, data)
    if files.path_of(case_id, stored) not in case.get("files", []):  # same file sent twice
        workflow.forget(case_id, files.save(case_id, stored, data), mask(name), user=user)
