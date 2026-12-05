"""Build sample inbound emails for development and tests."""

from app.email.mime import build_mime, new_message_id
from app.email.types import Address, Attachment, OutboundEmail


def sample_raw_email(
    *,
    from_email: str = "customer@example.com",
    from_name: str = "Casey Customer",
    to: str = "acme-support@in.dibsinbox.localhost",
    subject: str = "Help with my order",
    text: str = "Hi! My order #1234 hasn't arrived yet. Can you help?",
    html: str | None = None,
    message_id: str | None = None,
    in_reply_to: str | None = None,
    references: list[str] | None = None,
    attachments: list[Attachment] | None = None,
) -> str:
    msg = build_mime(
        OutboundEmail(
            from_=Address(from_email, from_name),
            to=[Address(to)],
            subject=subject,
            text=text,
            html=html,
            message_id=message_id or new_message_id(from_email.partition("@")[2]),
            in_reply_to=in_reply_to,
            references=references or ([in_reply_to] if in_reply_to else []),
            attachments=attachments or [],
        )
    )
    return msg.as_string()
