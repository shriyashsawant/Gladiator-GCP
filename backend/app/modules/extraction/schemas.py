from pydantic import BaseModel


class TextElement(BaseModel):
    source_id: str
    page: int | None
    text: str


class Extraction(BaseModel):
    elements: list[TextElement]
    needs_human: bool
    image_refs: list[str] = []
    reason: str | None = None
