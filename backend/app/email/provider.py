"""The EmailProvider interface. Providers are swapped with ``EMAIL_PROVIDER=local|resend``."""

from functools import lru_cache
from typing import Protocol

from app.config import get_settings
from app.email.types import InboundEmail, OutboundEmail


class EmailProvider(Protocol):
    name: str

    async def send(self, email: OutboundEmail) -> str:
        """Send an email; return the provider's message id."""
        ...

    async def parse_inbound(self, payload: dict) -> InboundEmail:
        """Turn a provider webhook payload into an InboundEmail."""
        ...

    def dedupe_key(self, payload: dict) -> str:
        """Stable key for a webhook payload, so provider retries are processed once."""
        ...


@lru_cache
def get_provider() -> EmailProvider:
    settings = get_settings()
    if settings.email_provider == "local":
        from app.email.local import LocalProvider

        return LocalProvider(host=settings.smtp_host, port=settings.smtp_port)
    raise RuntimeError(f"Unknown EMAIL_PROVIDER: {settings.email_provider}")
