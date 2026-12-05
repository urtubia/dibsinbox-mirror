"""Demo workspace for screenshots, the manual and trying the app (`python -m app.cli seed-demo`).

Everything is fictional (a bike shop called "Brightside Bikes"; people and addresses at
example.com/.org/.net). Data goes through the real services and the inbound pipeline, then
each conversation is moved back in time so the inbox looks lived-in.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.service import find_or_create_user
from app.email.local import LocalProvider
from app.email.samples import sample_raw_email
from app.email.types import Attachment
from app.models import (
    Activity,
    ActorKind,
    Conversation,
    ConversationStatus,
    Mailbox,
    Membership,
    Message,
    Role,
    User,
    Workspace,
)
from app.oauth.models import OAuthClient, OAuthGrant, OAuthToken
from app.services import (
    assignment,
    conversations,
    inbound,
    mailboxes,
    messages,
    saved_replies,
    tags,
    workspaces,
)
from app.services.context import ALL_SCOPES, Actor, Ctx

WORKSPACE = "Brightside Bikes"
OWNER_EMAIL = "maya.chen@example.com"
TEAM = [
    (OWNER_EMAIL, "Maya Chen", Role.owner),
    ("sam.rivera@example.com", "Sam Rivera", Role.admin),
    ("priya.patel@example.com", "Priya Patel", Role.member),
]
# A local client id (not an https URL), so nothing is ever fetched from the internet for it.
CLAUDE_CLIENT_ID = "demo-claude"


class DemoExists(Exception):
    pass


class Seeder:
    def __init__(self, session: AsyncSession, ws: Workspace, users: dict[str, User]):
        self.session = session
        self.ws = ws
        self.users = users
        self.provider = LocalProvider()

    def ctx(self, who: str, *, agent: bool = False) -> Ctx:
        user = self.users[who]
        role = next(r for e, _, r in TEAM if e == user.email)
        return Ctx(
            session=self.session,
            actor=Actor(
                user_id=user.id,
                workspace_id=self.ws.id,
                kind=ActorKind.agent if agent else ActorKind.user,
                role=Role.member if agent else role,
                scopes=frozenset({"inbox:read", "inbox:write"}) if agent else ALL_SCOPES,
                oauth_client_id=CLAUDE_CLIENT_ID if agent else None,
            ),
        )

    async def email(self, mailbox: Mailbox, **kw) -> Conversation:
        kw.setdefault("message_id", f"<{uuid.uuid4().hex}@mail.example.net>")
        raw = sample_raw_email(to=mailbox.inbound_address, **kw)
        payload = {"raw": raw, "recipients": [mailbox.inbound_address]}
        event_id, _ = await inbound.store_event(
            self.session, self.provider.name, self.provider.dedupe_key(payload), payload
        )
        await self.session.commit()
        result = await inbound.process_event(self.session, event_id, self.provider)
        assert result is not None, "demo email failed to ingest"
        return result.conversation

    async def last_header(self, conv: Conversation) -> str:
        """Message-ID of the newest message, so a customer's answer threads onto it."""
        return await self.session.scalar(
            select(Message.message_id_header)
            .where(Message.conversation_id == conv.id, Message.message_id_header.is_not(None))
            .order_by(Message.created_at.desc())
            .limit(1)
        )

    async def age(self, conv: Conversation, minutes: float) -> None:
        """Move everything that has happened in this conversation ``minutes`` into the past."""
        delta = timedelta(minutes=minutes)
        await self.session.execute(
            update(Message)
            .where(Message.conversation_id == conv.id)
            .values(
                created_at=Message.created_at - delta,
                updated_at=Message.updated_at - delta,
                sent_at=Message.sent_at - delta,
            )
        )
        await self.session.execute(
            update(Activity)
            .where(Activity.conversation_id == conv.id)
            .values(created_at=Activity.created_at - delta)
        )
        await self.session.execute(
            update(Conversation)
            .where(Conversation.id == conv.id)
            .values(
                created_at=Conversation.created_at - delta,
                updated_at=Conversation.updated_at - delta,
                last_message_at=Conversation.last_message_at - delta,
                closed_at=Conversation.closed_at - delta,
            )
        )
        await self.session.commit()


async def reset(session: AsyncSession) -> bool:
    """Delete the demo workspace (and everything in it). The demo users stay."""
    ws = await session.scalar(
        select(Workspace).where(Workspace.slug == workspaces.slugify(WORKSPACE))
    )
    if ws is None:
        return False
    await session.delete(ws)
    await session.commit()
    return True


async def seed(session: AsyncSession) -> Workspace:
    existing = await session.scalar(
        select(Workspace).where(Workspace.slug == workspaces.slugify(WORKSPACE))
    )
    if existing is not None:
        raise DemoExists(f"'{WORKSPACE}' already exists (id {existing.id})")

    users = {}
    for email, name, _ in TEAM:
        users[email] = await find_or_create_user(session, email, name)
        users[email].name = name
    owner = users[OWNER_EMAIL]
    ws = await workspaces.create_workspace(session, owner, WORKSPACE)
    for email, _, role in TEAM[1:]:
        session.add(Membership(user_id=users[email].id, workspace_id=ws.id, role=role))
    await session.commit()

    s = Seeder(session, ws, users)
    maya, sam, priya = (s.ctx(e) for e, _, _ in TEAM)
    claude = s.ctx(OWNER_EMAIL, agent=True)

    # ---- mailboxes, tags, saved replies, connected app
    support = await mailboxes.create_mailbox(
        maya,
        name="Support",
        from_address="support@brightside-bikes.example.com",
        from_name="Brightside Bikes",
        signature="Happy riding,\nThe Brightside Bikes team",
    )
    billing = await mailboxes.create_mailbox(
        maya,
        name="Billing",
        from_address="billing@brightside-bikes.example.com",
        from_name="Brightside Bikes Billing",
    )
    for name, color in [
        ("billing", "blue"),
        ("urgent", "red"),
        ("returns", "orange"),
        ("warranty", "purple"),
        ("vip", "green"),
    ]:
        await tags.create_tag(maya, name, color)
    await saved_replies.create_saved_reply(
        maya,
        title="Shipping times",
        body=(
            "Hi {{customer.first_name}},\n\nOrders ship within 1–2 business days and usually "
            "arrive 3–5 days later. You'll get a tracking link by email as soon as it leaves "
            "our workshop.\n\n{{user.first_name}}"
        ),
    )
    await saved_replies.create_saved_reply(
        maya,
        title="How to return an item",
        body=(
            "Hi {{customer.first_name}},\n\nNo problem! Reply with your order number and we'll "
            "email you a prepaid return label. Once the item is back, the refund or exchange "
            "takes 2–3 days.\n\n{{user.first_name}}"
        ),
    )
    await saved_replies.create_saved_reply(
        maya,
        title="Refund processed",
        body=(
            "Hi {{customer.first_name}},\n\nYour refund is on its way. Depending on your bank it "
            "shows up within 5–10 business days.\n\n{{user.first_name}}"
        ),
        mailbox_id=billing.id,
    )
    if (
        await session.scalar(select(OAuthClient).where(OAuthClient.client_id == CLAUDE_CLIENT_ID))
        is None
    ):
        session.add(
            OAuthClient(
                client_id=CLAUDE_CLIENT_ID,
                client_name="Claude",
                redirect_uris=["https://claude.ai/api/mcp/auth_callback"],
                source="dcr",
            )
        )
    grant = OAuthGrant(
        client_id=CLAUDE_CLIENT_ID,
        user_id=owner.id,
        workspace_id=ws.id,
        scopes="inbox:read inbox:write offline_access",
        created_at=datetime.now(UTC) - timedelta(days=6),
        last_used_at=datetime.now(UTC) - timedelta(minutes=8),
    )
    session.add(grant)
    await session.flush()
    # A connection only counts once it has produced a token; this one is random and unusable.
    session.add(
        OAuthToken(
            token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
            kind="refresh",
            grant_id=grant.id,
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )
    )
    await maya.commit()

    # ---- conversations (oldest first)

    c = await s.email(
        support,
        from_email="robin.smith@example.org",
        from_name="Robin Smith",
        subject="Do you ship to Canada?",
        text="Hello! I'm in Vancouver and love the Trailblazer 2. Do you ship to Canada?\n\nRobin",
    )
    await s.age(c, 60 * 30)
    await assignment.assign_to_me(maya, c.number)
    await messages.reply(
        maya,
        c.number,
        body_text=(
            "Hi Robin,\n\nWe do! Shipping to Canada takes 5–7 business days and duties are "
            "included at checkout.\n\nMaya"
        ),
        status_after=ConversationStatus.closed,
    )
    await maya.commit()
    await s.age(c, 60 * 24 * 2)

    c = await s.email(
        support,
        from_email="winner@prizes.example.net",
        from_name="Prize Department",
        subject="CONGRATULATIONS!!! You won a FREE cruise",
        text="Click here to claim your prize before midnight!!!",
    )
    await conversations.set_status(sam, c.number, ConversationStatus.spam)
    await sam.commit()
    await s.age(c, 60 * 26)

    c = await s.email(
        support,
        from_email="chris.doe@example.com",
        from_name="Chris Doe",
        subject="Brakes squeaking after service",
        text=(
            "Hi,\n\nI picked up my bike from your workshop on Saturday and the front brake has "
            "been squeaking ever since. Is that normal for new pads?\n\nThanks,\nChris"
        ),
    )
    await s.age(c, 60 * 20)
    await assignment.assign_to_me(priya, c.number)
    await messages.reply(
        priya,
        c.number,
        body_text=(
            "Hi Chris,\n\nNew pads can squeak for the first 20–30 rides while they bed in. "
            "If it's still squeaking next week, bring it by and we'll adjust it for free.\n\n"
            "Priya"
        ),
        status_after=ConversationStatus.pending,
    )
    await priya.commit()
    await s.age(c, 60 * 18)
    in_reply_to = await s.last_header(c)
    await s.email(
        support,
        from_email="chris.doe@example.com",
        from_name="Chris Doe",
        subject="Re: Brakes squeaking after service",
        in_reply_to=in_reply_to,
        references=[in_reply_to],
        text="It's still squeaking. Can I come in on Thursday afternoon?",
        html=(
            "<p>It's still squeaking. Can I come in on <b>Thursday afternoon</b>?</p>"
            "<p>Chris</p>"
            '<div class="gmail_quote"><div>On Mon, Priya Patel wrote:</div>'
            "<blockquote>New pads can squeak for the first 20–30 rides while they bed in. "
            "If it's still squeaking next week, bring it by and we'll adjust it for free."
            "</blockquote></div>"
        ),
    )
    await s.age(c, 95)

    c = await s.email(
        billing,
        from_email="taylor.morgan@example.com",
        from_name="Taylor Morgan",
        subject="Charged twice for order #4790",
        text=(
            "Hi, my card was charged twice ($649.00 each) for order #4790. Please refund the "
            "duplicate charge.\n\nTaylor"
        ),
    )
    await tags.add_tags(sam, c.number, ["billing", "urgent"])
    await assignment.assign_to_me(sam, c.number)
    await s.age(c, 60 * 5)
    await messages.add_note(
        sam,
        c.number,
        body_text="Confirmed in the payment dashboard: duplicate charge. Refund issued.",
    )
    await messages.reply(
        sam,
        c.number,
        body_text=(
            "Hi Taylor,\n\nSorry about that! The duplicate charge has been refunded. Depending "
            "on your bank it shows up within 5–10 business days.\n\nSam"
        ),
        status_after=ConversationStatus.pending,
    )
    await sam.commit()
    await s.age(c, 60 * 3)

    c = await s.email(
        support,
        from_email="jamie.fox@example.org",
        from_name="Jamie Fox",
        subject="Bike fitting appointment",
        text="Could I book a bike fitting next month? I'm free most weekday mornings.\n\nJamie",
    )
    await assignment.assign_to_me(maya, c.number)
    await messages.add_note(
        maya, c.number, body_text="Booking opens on the 1st; picking this up then."
    )
    await conversations.snooze(maya, c.number, datetime.now(UTC) + timedelta(days=3))
    await maya.commit()
    await s.age(c, 60 * 4)

    c = await s.email(
        support,
        from_email="pat.quinn@example.net",
        from_name="Pat Quinn",
        subject="Warranty claim: cracked frame",
        text=(
            "Hello,\n\nI found a crack near the bottom bracket of my Roadster 3 (bought 14 "
            "months ago). Photos attached. Is this covered by the warranty?\n\nPat Quinn"
        ),
        attachments=[
            # Placeholder bytes, sized like the real thing.
            Attachment("frame-crack.jpg", "image/jpeg", b"\xff\xd8\xff" + bytes(254_000)),
            Attachment("receipt.pdf", "application/pdf", b"%PDF-1.4\n" + bytes(38_500)),
        ],
    )
    await tags.add_tags(maya, c.number, ["warranty"])
    await assignment.assign_to_me(maya, c.number)
    await messages.save_draft(
        claude,
        c.number,
        body_text=(
            "Hi Pat,\n\nThanks for the photos. Frames are covered for 5 years, so this is "
            "covered. We'll send a prepaid label so you can ship the frame to us, and we'll "
            "replace it within 2 weeks.\n\nMaya"
        ),
    )
    await claude.commit()
    await s.age(c, 70)

    c = await s.email(
        billing,
        from_email="morgan.diaz@example.com",
        from_name="Morgan Diaz",
        subject="Invoice for company purchase",
        text=(
            "Hi there,\n\nWe bought 6 commuter bikes for our office last week. Could you send an "
            "invoice with our company details (Diaz Design Studio, VAT DE123456789)?\n\nMorgan"
        ),
    )
    await tags.add_tags(sam, c.number, ["billing", "vip"])
    await sam.commit()
    await s.age(c, 45)

    c = await s.email(
        support,
        from_email="alex.kim@example.com",
        from_name="Alex Kim",
        subject="Wrong helmet size, can I exchange it?",
        text=(
            "Hi! The helmet I ordered (size M) is too small. Can I exchange it for an L?\n\nAlex"
        ),
    )
    await tags.add_tags(priya, c.number, ["returns"])
    await assignment.assign(maya, c.number, users["priya.patel@example.com"].id)
    await messages.add_note(
        maya, c.number, body_text="@Priya can you take this one? L is in stock."
    )
    await maya.commit()
    await s.age(c, 25)

    c = await s.email(
        support,
        from_email="jordan.lee@example.com",
        from_name="Jordan Lee",
        subject="Order #4821 hasn't arrived",
        text=(
            "Hi,\n\nI ordered a Trailblazer 2 eight days ago (order #4821) and the tracking "
            "hasn't updated since Tuesday. Can you check what's going on?\n\nThanks,\nJordan"
        ),
    )
    await s.age(c, 12)

    c = await s.email(
        support,
        from_email="sky.nguyen@example.org",
        from_name="Sky Nguyen",
        subject="Tubeless conversion?",
        text="Can my Gravel 1 be converted to tubeless tires? If so, how much would that cost?",
    )
    await s.age(c, 3)
    return ws
