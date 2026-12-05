"""Resend provider (https://resend.com).

Outbound: ``POST /emails`` with our own Message-ID / In-Reply-To / References headers, so
threading works the same as with the local provider.

Inbound: Resend posts an ``email.received`` webhook that carries only metadata. When the stored
event is processed we fetch the full message from the Receiving API: preferably the original
RFC 822 source (``raw.download_url``) parsed with the same code as the local provider, otherwise
the JSON body plus each attachment's download URL.

Webhooks are signed with Svix (``svix-id`` / ``svix-timestamp`` / ``svix-signature``).
"""

import base64
import binascii
import hashlib
import hmac
import time
from collections.abc import Mapping

import httpx

from app.email.mime import new_message_id, parse_message_ids, parse_mime
from app.email.types import Address, Attachment, InboundEmail, OutboundEmail

API_URL = "https://api.resend.com"
RECEIVED_EVENT = "email.received"
SIGNATURE_TOLERANCE_SECONDS = 5 * 60


def _fmt(addr: Address) -> str:
    if not addr.name:
        return addr.email
    name = addr.name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{name}" <{addr.email}>'


def _parse_addr(value: str) -> Address:
    from email.utils import parseaddr

    name, email = parseaddr(value)
    return Address(email=email or value, name=name)


def verify_svix_signature(
    secret: str,
    headers: Mapping[str, str],
    body: bytes,
    *,
    now: float | None = None,
    tolerance: int = SIGNATURE_TOLERANCE_SECONDS,
) -> bool:
    """Check a Svix-signed webhook (the scheme Resend uses). Constant-time; rejects stale ones."""
    msg_id = headers.get("svix-id") or headers.get("webhook-id")
    timestamp = headers.get("svix-timestamp") or headers.get("webhook-timestamp")
    signatures = headers.get("svix-signature") or headers.get("webhook-signature")
    if not (secret and msg_id and timestamp and signatures):
        return False
    try:
        ts = int(timestamp)
        key = base64.b64decode(secret.removeprefix("whsec_"))
    except (ValueError, binascii.Error):
        return False
    if abs((now if now is not None else time.time()) - ts) > tolerance:
        return False
    signed = f"{msg_id}.{timestamp}.".encode() + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for sig in signatures.split():
        version, _, value = sig.partition(",")
        if version == "v1" and hmac.compare_digest(value, expected):
            return True
    return False


class ResendProvider:
    name = "resend"

    def __init__(
        self,
        api_key: str,
        webhook_secret: str = "",
        *,
        base_url: str = API_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        if not api_key:
            raise RuntimeError("RESEND_API_KEY is required when EMAIL_PROVIDER=resend")
        self.api_key = api_key
        self.webhook_secret = webhook_secret
        self.base_url = base_url
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=30,
            transport=self.transport,
        )

    async def _download(self, url: str) -> bytes:
        """Fetch a pre-signed download URL (no API key: it must not leak to the storage host)."""
        async with httpx.AsyncClient(timeout=60, transport=self.transport) as client:
            r = await client.get(url)
            r.raise_for_status()
            return r.content

    # ---- outbound ----

    def build_payload(self, email: OutboundEmail) -> tuple[dict, str]:
        message_id = email.message_id or new_message_id(email.from_.email.partition("@")[2])
        headers = {"Message-ID": message_id, **email.headers}
        if email.in_reply_to:
            headers["In-Reply-To"] = email.in_reply_to
        if email.references:
            headers["References"] = " ".join(email.references)
        payload: dict = {
            "from": _fmt(email.from_),
            "to": [_fmt(a) for a in email.to],
            "subject": email.subject,
            "text": email.text or "",
            "headers": headers,
        }
        if email.html:
            payload["html"] = email.html
        if email.cc:
            payload["cc"] = [_fmt(a) for a in email.cc]
        if email.bcc:
            payload["bcc"] = [_fmt(a) for a in email.bcc]
        if email.reply_to:
            payload["reply_to"] = _fmt(email.reply_to)
        if email.attachments:
            payload["attachments"] = [
                {
                    "filename": a.filename,
                    "content": base64.b64encode(a.data).decode(),
                    "content_type": a.content_type,
                    **({"content_id": a.content_id} if a.content_id else {}),
                }
                for a in email.attachments
            ]
        return payload, message_id

    async def send(self, email: OutboundEmail) -> str:
        payload, message_id = self.build_payload(email)
        async with self._client() as client:
            # The Message-ID doubles as the idempotency key, so a retried send isn't duplicated.
            r = await client.post(
                "/emails", json=payload, headers={"Idempotency-Key": message_id[:256]}
            )
        if r.status_code >= 400:
            raise RuntimeError(f"Resend {r.status_code}: {_error_message(r)}")
        return r.json()["id"]

    # ---- inbound ----

    def verify_webhook(self, headers: Mapping[str, str], body: bytes) -> bool:
        return verify_svix_signature(self.webhook_secret, headers, body)

    def ignores(self, payload: dict) -> bool:
        """Webhook events other than received email (delivery, bounces...) aren't ingested."""
        return payload.get("type") != RECEIVED_EVENT

    def dedupe_key(self, payload: dict) -> str:
        return f"resend:{payload['data']['email_id']}"

    async def parse_inbound(self, payload: dict) -> InboundEmail:
        data = payload["data"]
        async with self._client() as client:
            # cid: keeps inline images pointing at their attachments, as in a raw message.
            r = await client.get(
                f"/emails/receiving/{data['email_id']}", params={"html_format": "cid"}
            )
            r.raise_for_status()
            full = r.json()
            recipients = [*(full.get("received_for") or []), *(full.get("to") or [])]

            raw_url = (full.get("raw") or {}).get("download_url")
            if raw_url:
                return parse_mime(await self._download(raw_url), recipients=recipients)
            return await self._from_json(client, full, recipients)

    async def _from_json(
        self, client: httpx.AsyncClient, full: dict, recipients: list[str]
    ) -> InboundEmail:
        headers = {k.lower(): v for k, v in (full.get("headers") or {}).items()}
        attachments: list[Attachment] = []
        if full.get("attachments"):
            listing = await client.get(f"/emails/receiving/{full['id']}/attachments?limit=100")
            listing.raise_for_status()
            for item in listing.json().get("data", []):
                attachments.append(
                    Attachment(
                        filename=item.get("filename") or "attachment",
                        content_type=item.get("content_type") or "application/octet-stream",
                        data=await self._download(item["download_url"]),
                        content_id=item.get("content_id"),
                    )
                )
        in_reply_to = parse_message_ids(headers.get("in-reply-to"))
        message_ids = parse_message_ids(full.get("message_id") or headers.get("message-id"))
        return InboundEmail(
            from_=_parse_addr(headers.get("from") or full.get("from") or "unknown@invalid"),
            to=[_parse_addr(a) for a in full.get("to") or []],
            cc=[_parse_addr(a) for a in full.get("cc") or []],
            subject=(full.get("subject") or "").strip(),
            text=full.get("text") or "",
            html=full.get("html") or "",
            recipients=[r.lower() for r in recipients],
            message_id=message_ids[0] if message_ids else None,
            in_reply_to=in_reply_to[0] if in_reply_to else None,
            references=parse_message_ids(headers.get("references")),
            attachments=attachments,
            headers={k: v for k, v in headers.items() if k.startswith(("x-", "auto-"))},
        )


def _error_message(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return r.text[:500]
    return str(body.get("message") or body)[:500]
