"""Validate supporting files before sending any bytes to storage."""

import logging
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath

from PIL import Image
from pypdf import PageObject, PdfReader, apply_configuration
from pypdf.generic import ArrayObject, DictionaryObject

from app.errors.domain import AppError
from app.modules.intake.limits import MAX_BYTES, invalid_file, too_large
from app.modules.intake.word import check_docx

_MAX_PIXELS = 20_000_000
_PDF = "application/pdf"
_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_IMAGES = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
_TYPES = {".pdf": _PDF, ".docx": _DOCX, ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
          ".png": "image/png", ".webp": "image/webp"}
_GENERIC_TYPES = {None, "application/octet-stream"}

# pypdf warnings can include values taken from a document.
_pdf_logger = logging.getLogger("pypdf")
_pdf_logger.addHandler(logging.NullHandler())
_pdf_logger.propagate = False


@dataclass(frozen=True, slots=True)
class Document:
    data: bytes
    content_type: str
    extension: str
    expanded_size: int

    @property
    def is_image(self) -> bool:
        return self.content_type in _IMAGES

    @property
    def object_name(self) -> str:
        return f"{sha256(self.data).hexdigest()}{self.extension}"


def check_size(data: bytes) -> None:
    if len(data) > MAX_BYTES:
        raise too_large()
    if not data:
        raise invalid_file()


def _check_pdf(data: bytes) -> None:
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise invalid_file()
    pdf = PdfReader(BytesIO(data), strict=True)
    if pdf.is_encrypted:
        raise invalid_file()
    pages = len(pdf.pages)
    if pages > 20:
        raise too_large()
    if not pages:
        raise invalid_file()
    _check_pdf_objects(pdf)


def _check_pdf_objects(pdf: PdfReader) -> None:
    root = pdf.root_object
    if {"/OpenAction", "/AA", "/AF", "/AcroForm"}.intersection(root):
        raise invalid_file()
    if "/Names" in root:
        names = root["/Names"]
        blocked = {"/EmbeddedFiles", "/JavaScript"}
        if not isinstance(names, DictionaryObject) or blocked.intersection(names):
            raise invalid_file()
    for page in pdf.pages:
        _check_pdf_page(page)


def _check_pdf_page(page: PageObject) -> None:
    if "/AA" in page or "/AF" in page:
        raise invalid_file()
    if "/Annots" not in page:
        return
    annotations = page["/Annots"]
    if not isinstance(annotations, ArrayObject):
        raise invalid_file()
    for annotation in annotations:
        item = annotation.get_object()
        if not isinstance(item, DictionaryObject):
            raise invalid_file()
        if {"/A", "/AA", "/AF"}.intersection(item) or item.get("/Subtype") in {
            "/FileAttachment", "/RichMedia", "/Movie", "/Sound", "/Screen", "/3D",
        }:
            raise invalid_file()


def _check_image(data: bytes, expected: str) -> None:
    if expected == "PNG" and not data.endswith(b"\0\0\0\0IEND\xaeB\x60\x82"):
        raise invalid_file()
    if expected == "JPEG" and not data.endswith(b"\xff\xd9"):
        raise invalid_file()
    if expected == "WEBP" and int.from_bytes(data[4:8], "little") + 8 != len(data):
        raise invalid_file()
    with Image.open(BytesIO(data), formats=[expected]) as image:
        if image.width * image.height > _MAX_PIXELS:
            raise too_large()
        if getattr(image, "n_frames", 1) != 1:
            raise invalid_file()
        image.verify()
    # Some formats check truncated image data only when decoded.
    with Image.open(BytesIO(data), formats=[expected]) as image:
        image.load()


def validate_document(filename: str | None, declared: str | None, data: bytes) -> Document:
    check_size(data)
    extension = PurePosixPath(filename or "").suffix.lower()
    expected = _TYPES.get(extension)
    if expected is None or (declared not in _GENERIC_TYPES and declared != expected):
        raise invalid_file()
    expanded_size = len(data)
    try:
        if expected == _PDF:
            with apply_configuration(
                maximum_declared_stream_length=MAX_BYTES, zlib_maximum_output_length=MAX_BYTES,
                page_tree_maximum_entries=200, array_maximum_element_count=20_000,
            ):
                _check_pdf(data)
        elif expected == _DOCX:
            expanded_size = max(expanded_size, check_docx(data, MAX_BYTES))
        else:
            _check_image(data, _IMAGES[expected])
    except AppError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise too_large() from None
    except Exception:
        # Parsers can include user data in exception messages.
        raise invalid_file() from None
    return Document(data, expected, ".jpg" if extension == ".jpeg" else extension, expanded_size)
