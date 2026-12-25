"""Authorize and publish uploads after validation and successful object writes."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from typing import Any, BinaryIO

from app.core.identity import Role, User
from app.errors.codes import ErrorCode
from app.errors.domain import AppError
from app.errors.temporary import is_temporary
from app.modules.cases.schemas import Case
from app.modules.cases.service import require_case_access
from app.modules.cases.store import get_store
from app.modules.intake.documents import Document, check_size, validate_document
from app.modules.intake.limits import MAX_BYTES
from app.modules.intake.mail import Mail, parse_email
from app.modules.intake.service import build_case, process_saved_email, submission_response
from app.modules.intake.storage import UploadBatch, get_archive, staging, unavailable
from app.modules.workflow import service as workflow

_CASE_KEY = re.compile(r"[A-Za-z0-9_-]{1,128}")


def _read(file: BinaryIO) -> bytes:
    data = file.read(MAX_BYTES + 1)
    check_size(data)
    return data


def _object_key(case_id: str, document: Document) -> str:
    return f"cases/{case_id}/documents/{document.object_name}"


@contextmanager
def _publish(case_id: str, batch: UploadBatch) -> Iterator[None]:
    try:
        yield
    except Exception as error:
        # A delayed commit can arrive after a read. Leave its objects in place for a retry.
        if is_temporary(error):
            raise
        current = get_store().get(case_id) or {}
        references = {
            current.get("original_eml_ref"), *current.get("document_refs", []),
            *current.get("uploaded_image_refs", []), *current.get("image_refs", []),
        }
        if all(batch.archive.reference(key) not in references for key in batch.created):
            batch.discard()
        raise


def _link_document(case_id: str, case: dict[str, Any], document: Document) -> None:
    archive = get_archive()
    key = _object_key(case_id, document)
    field = "uploaded_image_refs" if document.is_image else "document_refs"
    current = case.get(field, [])
    if archive.reference(key) in current:
        return
    with staging(archive) as batch:
        added = batch.put(key, document.data, document.content_type)
    fields = {field: [*current, added]}
    if document.is_image:
        fields["image_refs"] = list(dict.fromkeys([*case.get("image_refs", []), added]))
    with _publish(case_id, batch):
        workflow.forget(case_id, file_refs=fields, expected=case)


def upload_document(
    case_id: str, user: User, filename: str | None, declared: str | None, file: BinaryIO,
) -> None:
    if not _CASE_KEY.fullmatch(case_id):
        raise AppError(ErrorCode.NOT_FOUND, "No accessible case.", 404)
    try:
        with workflow.only_one(case_id):
            case = require_case_access(get_store().get(case_id), user)
            if case["status"] in workflow.DECIDED:
                message = "A decided case takes no new files."
                raise AppError(ErrorCode.ALREADY_PROCESSED, message, 409)
            document = validate_document(filename, declared, _read(file))
            _link_document(case_id, case, document)
    except AppError:
        raise
    except Exception:
        raise unavailable() from None


def upload_email(user: User, filename: str | None, declared: str | None, file: BinaryIO) -> Case:
    if user.role not in (Role.AGENT, Role.OFFICER):
        raise AppError(ErrorCode.FORBIDDEN, "Your role cannot upload files.", 403)
    try:
        raw = _read(file)
        mail = parse_email(filename, declared, raw)
        case_id = f"DSP-{sha256(b'EML\0' + raw).hexdigest()}"
        with workflow.only_one(case_id):
            existing = get_store().get(case_id)
            assignee = user.user_id if user.role is Role.OFFICER else None
            case = build_case(mail.submission, case_id, assigned_to=assignee)
            if existing is not None:
                return submission_response(case, require_case_access(existing, user))
            _save_email(case, raw, mail)
            return process_saved_email(case, user)
    except AppError:
        raise
    except Exception:
        raise unavailable() from None


def _save_email(case: Case, raw: bytes, mail: Mail) -> None:
    document_refs: list[str] = []
    with staging(get_archive()) as batch:
        for document in {doc.object_name: doc for doc in mail.documents}.values():
            key = _object_key(case.case_id, document)
            ref = batch.put(key, document.data, document.content_type)
            (case.image_refs if document.is_image else document_refs).append(ref)
        original = batch.put(f"cases/{case.case_id}/original.eml", raw, "message/rfc822")
    fields = {
        **case.model_dump(mode="json"),
        "original_eml_ref": original,
        "document_refs": document_refs,
        "uploaded_image_refs": case.image_refs,
        "message_identifiers": mail.identifiers,
    }
    with _publish(case.case_id, batch):
        if not get_store().write_if_unchanged(case.case_id, None, fields):
            raise AppError(ErrorCode.BUSY, "The case changed. Reload and retry.", 409, True)
