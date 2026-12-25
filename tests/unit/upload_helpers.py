from email.message import EmailMessage
from io import BytesIO

from PIL import Image
from pypdf import PdfWriter

from app.core.identity import Role, User, issue_token
from app.core.settings import Settings


def auth(role: Role = Role.OFFICER, user_id: str = "officer") -> dict[str, str]:
    token = issue_token(User(user_id=user_id, role=role), Settings(jwt_secret="x" * 32))
    return {"Authorization": f"Bearer {token}"}


class FakeArchive:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}
        self.calls = 0
        self.fail_on = 0

    def reference(self, key: str) -> str:
        return f"gs://test-private/{key}"

    def check_private(self) -> None:
        pass

    def remove(self, key: str, generation: int) -> None:
        self.data.pop(key)

    def put(self, key: str, data: bytes, content_type: str) -> int | None:
        self.calls += 1
        if self.calls == self.fail_on:
            raise RuntimeError("synthetic secret from storage")
        if key in self.data:
            return None
        self.data[key] = data
        return self.calls


def pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    target = BytesIO()
    writer.write(target)
    return target.getvalue()


def png() -> bytes:
    target = BytesIO()
    Image.new("RGB", (2, 2)).save(target, format="PNG")
    return target.getvalue()


def email() -> EmailMessage:
    message = EmailMessage()
    message["From"] = "Synthetic Customer <person@example.test>"
    message["Subject"] = "Card 1234 5678 9012 3456"
    message["Message-ID"] = "<private-message@example.test>"
    message["References"] = "<prior@example.test>"
    message["Auto-Submitted"] = "auto-replied"
    message.set_content("Investigate account number 123456789.")
    return message
