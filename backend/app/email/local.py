"""Local development provider.

Outbound: SMTP to Mailpit (UI on :8025). Inbound: payload ``{"raw": "<RFC 822 message>",
"recipients": [...]}`` — posted by ``scripts/inbound_sample.py`` or the dev endpoint, so the
whole flow works offline without spending provider quota.
"""

import hashlib

import aiosmtplib

from app.email.mime import build_mime, parse_message_ids, parse_mime
from app.email.types import InboundEmail, OutboundEmail


class LocalProvider:
    name = "local"

    def __init__(self, host: str = "localhost", port: int = 1025):
        self.host = host
        self.port = port

    async def send(self, email: OutboundEmail) -> str:
        msg = build_mime(email)
        recipients = [a.email for a in [*email.to, *email.cc, *email.bcc]]
        await aiosmtplib.send(
            msg, hostname=self.host, port=self.port, recipients=recipients, timeout=10
        )
        return str(msg["Message-ID"])

    async def parse_inbound(self, payload: dict) -> InboundEmail:
        return parse_mime(payload["raw"].encode(), recipients=payload.get("recipients"))

    def dedupe_key(self, payload: dict) -> str:
        raw = payload["raw"]
        head = raw.split("\n\n", 1)[0].split("\r\n\r\n", 1)[0]
        for line in head.splitlines():
            if line.lower().startswith("message-id:"):
                ids = parse_message_ids(line)
                if ids:
                    return f"local:{ids[0]}"
        return "local:sha256:" + hashlib.sha256(raw.encode()).hexdigest()
