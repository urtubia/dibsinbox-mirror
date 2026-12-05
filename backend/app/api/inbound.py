"""Inbound email webhooks + a dev-only endpoint that injects sample emails."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, EmailStr

from app.api.deps import SessionDep
from app.config import get_settings
from app.email.local import LocalProvider
from app.email.provider import EmailProvider, get_provider
from app.email.samples import sample_raw_email
from app.services import inbound
from app.services.errors import Forbidden, NotFound

router = APIRouter(tags=["inbound"])


def provider_for(name: str) -> EmailProvider:
    settings = get_settings()
    if name == "local":
        if not settings.is_dev:
            raise NotFound("Unknown provider")
        return get_provider() if settings.email_provider == "local" else LocalProvider()
    provider = get_provider()
    if provider.name != name:
        raise NotFound("Unknown provider")
    return provider


async def _store_and_process(session, provider: EmailProvider, payload: dict) -> dict:
    event_id, created = await inbound.store_event(
        session, provider.name, provider.dedupe_key(payload), payload
    )
    await session.commit()  # store first ...
    result = await inbound.process_event(session, event_id, provider)  # ... process second
    out: dict = {"event_id": str(event_id), "duplicate_event": not created}
    if result is not None:
        out |= {
            "conversation_id": str(result.conversation.id),
            "conversation_number": result.conversation.number,
            "message_id": str(result.message.id),
            "created_conversation": result.created_conversation,
        }
    return out


@router.post("/inbound/{provider_name}")
async def inbound_webhook(provider_name: str, request: Request, session: SessionDep) -> dict:
    """Provider webhook. Always 200 once stored, so providers don't retry parse failures."""
    provider = provider_for(provider_name)
    body = await request.body()
    verify = getattr(provider, "verify_webhook", None)
    if verify is not None and not verify(request.headers, body):
        raise Forbidden("Invalid webhook signature")
    payload = await request.json()
    ignores = getattr(provider, "ignores", None)
    if ignores is not None and ignores(payload):
        return {"ignored": True}  # e.g. delivery/bounce events: acknowledged, not stored
    return await _store_and_process(session, provider, payload)


class DevInbound(BaseModel):
    to: str
    from_email: EmailStr = "customer@example.com"
    from_name: str = "Casey Customer"
    subject: str = "Help with my order"
    text: str = "Hi! My order #1234 hasn't arrived yet. Can you help?"
    html: str | None = None
    in_reply_to: str | None = None
    message_id: str | None = None


@router.post("/dev/inbound")
async def dev_inbound(body: DevInbound, session: SessionDep) -> dict:
    """Dev only: inject a sample inbound email through the real pipeline."""
    if not get_settings().is_dev:
        raise NotFound("Not found")
    raw = sample_raw_email(
        from_email=body.from_email,
        from_name=body.from_name,
        to=body.to,
        subject=body.subject,
        text=body.text,
        html=body.html,
        in_reply_to=body.in_reply_to,
        message_id=body.message_id,
    )
    return await _store_and_process(session, LocalProvider(), {"raw": raw, "recipients": [body.to]})
