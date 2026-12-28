"""The text read from a case, and whether a person must look."""

from pydantic import BaseModel, model_validator


class TextElement(BaseModel):
    source_id: str
    page: int | None
    text: str


# The text is stored twice (the body and the checkpoint) in one document of at most 1 MiB.
MAX_TEXT_BYTES = 200_000


class Extraction(BaseModel):
    elements: list[TextElement]
    needs_human: bool
    image_refs: list[str] = []
    reason: str | None = None

    @model_validator(mode="after")
    def fits_in_the_case_document(self) -> "Extraction":
        room = MAX_TEXT_BYTES
        for count, element in enumerate(self.elements):
            room -= len(element.text.encode())
            if room < 0:
                self.elements = self.elements[:count]
                self.needs_human = True
                self.reason = "Too long to read automatically. Open the original."
                break
        return self
