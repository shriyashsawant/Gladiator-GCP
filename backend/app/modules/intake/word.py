"""Check text-only Word packages without extracting files to disk."""

from io import BytesIO
from pathlib import PurePosixPath
from xml.etree.ElementTree import Element
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from defusedxml import ElementTree  # type: ignore[import-untyped]

from app.modules.intake.limits import invalid_file, too_large

_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_RELS = f"{{{_PACKAGE}/relationships}}"
_TYPES = f"{{{_PACKAGE}/content-types}}"
_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_REQUIRED = {"[Content_Types].xml", "_rels/.rels", "word/document.xml"}
_UNSAFE_ELEMENTS = {
    _WORD + tag for tag in ("object", "altChunk", "drawing", "pict", "instrText", "fldSimple",
                           "control")
}
_BLOCKED = {
    "attachedtemplate", "afchunk", "oleobject", "package", "image", "control", "vbaproject",
    "activexcontrolbinary", "externallink",
}


def _check_relationships(root: Element, name: str) -> None:
    if root.tag != _RELS + "Relationships":
        raise invalid_file()
    main_targets = []
    for node in root:
        target = node.get("Target", "")
        kind = node.get("Type", "").rsplit("/", 1)[-1].lower()
        if node.tag != _RELS + "Relationship" or not target or not kind:
            raise invalid_file()
        if node.get("TargetMode", "Internal") != "Internal" or kind in _BLOCKED:
            raise invalid_file()
        if ":" in target or "\\" in target or target.startswith("//"):
            raise invalid_file()
        if kind == "officedocument":
            main_targets.append(target.removeprefix("/"))
    if name == "_rels/.rels" and main_targets != ["word/document.xml"]:
        raise invalid_file()


def _check_xml(archive: ZipFile, name: str) -> None:
    root: Element = ElementTree.fromstring(archive.read(name), forbid_dtd=True)
    if name.endswith(".rels"):
        _check_relationships(root, name)
    if name == "word/document.xml":
        if root.tag != _WORD + "document" or root.find(_WORD + "body") is None:
            raise invalid_file()
    if name == "[Content_Types].xml":
        main = [node.get("ContentType") for node in root
                if node.get("PartName") == "/word/document.xml"]
        if root.tag != _TYPES + "Types" or main != [_MAIN]:
            raise invalid_file()
    for element in root.iter():
        if element.tag in _UNSAFE_ELEMENTS:
            raise invalid_file()


def _safe_path(name: str) -> bool:
    path = PurePosixPath(name)
    return (
        not path.is_absolute() and ".." not in path.parts and str(path) == name.rstrip("/")
        and not any(char in name for char in "\\:%")
        and not name.casefold().startswith(("word/media/", "word/embeddings/", "word/activex/"))
    )


def _check_entry(archive: ZipFile, entry: ZipInfo) -> None:
    if not _safe_path(entry.orig_filename) or entry.orig_filename != entry.filename:
        raise invalid_file()
    if entry.is_dir() and not entry.file_size:
        return
    if entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED) or entry.flag_bits & 1:
        raise invalid_file()
    if not entry.filename.endswith((".xml", ".rels")):
        raise invalid_file()
    _check_xml(archive, entry.filename)


def check_docx(data: bytes, maximum: int) -> int:
    if not data.startswith(b"PK\x03\x04"):
        raise invalid_file()
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        expanded = sum(entry.file_size for entry in entries)
        if len(entries) > 512 or expanded > maximum:
            raise too_large()
        names = archive.namelist()
        if len({name.casefold() for name in names}) != len(names) or not _REQUIRED.issubset(names):
            raise invalid_file()
        for entry in entries:
            _check_entry(archive, entry)
    return expanded
