"""In-memory provider for tests: records what would have been sent."""

from app.email.local import LocalProvider
from app.email.types import OutboundEmail


class FakeProvider(LocalProvider):
    name = "local"

    def __init__(self):
        super().__init__()
        self.sent: list[OutboundEmail] = []
        self.fail_with: Exception | None = None

    async def send(self, email: OutboundEmail) -> str:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(email)
        return email.message_id or f"<fake-{len(self.sent)}@test>"
