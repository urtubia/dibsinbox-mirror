from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from app.models import Conversation, ConversationStatus, Role
from app.services import conversations
from app.services.errors import Forbidden, Invalid
from tests.factories import (
    add_member,
    ctx_for,
    deliver_email,
    make_mailbox,
    make_user,
    make_workspace,
)

MAYA = {"X-Dev-User": "maya@acme.test"}


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya")
    sam = await make_user(db, "sam@acme.test", "Sam")
    ws = await make_workspace(db, slug="acme", owner=maya)
    await add_member(db, ws, sam)
    support = await make_mailbox(db, ws, "Support")
    sales = await make_mailbox(db, ws, "Sales")
    convs = []
    for i in range(5):
        r = await deliver_email(db, support if i < 4 else sales, subject=f"Question {i}")
        convs.append(r.conversation)
    convs[0].assignee_id = maya.id
    convs[1].assignee_id = sam.id
    convs[2].status = ConversationStatus.pending
    await db.flush()
    return dict(maya=maya, sam=sam, ws=ws, support=support, sales=sales, convs=convs)


async def test_queues_and_filters(client, world):
    ws = world["ws"]
    base = f"/api/w/{ws.id}/conversations"

    async def numbers(params=""):
        r = await client.get(f"{base}?{params}", headers=MAYA)
        assert r.status_code == 200, r.text
        return sorted(c["number"] for c in r.json()["items"])

    assert await numbers() == [1, 2, 4, 5]  # open only by default
    assert await numbers("queue=mine") == [1]
    assert await numbers("queue=unassigned") == [4, 5]
    assert await numbers("queue=assigned") == [1, 2]
    assert await numbers(f"mailbox_id={world['sales'].id}") == [5]
    assert await numbers("status=pending") == [3]
    assert await numbers("status=open&status=pending") == [1, 2, 3, 4, 5]
    assert await numbers(f"assignee_id={world['sam'].id}") == [2]
    assert await numbers("contact=CUSTOMER@example.com") == [1, 2, 4, 5]


async def test_list_item_shape(client, world):
    r = await client.get(f"/api/w/{world['ws'].id}/conversations?queue=mine", headers=MAYA)
    [item] = r.json()["items"]
    assert item["subject"] == "Question 0"
    assert item["preview"].startswith("Hi! My order")
    assert item["assignee"]["name"] == "Maya"
    assert item["contact"]["email"] == "customer@example.com"
    assert item["mailbox"]["name"] == "Support"
    assert item["tags"] == []


async def test_cursor_pagination_is_stable(client, world):
    base = f"/api/w/{world['ws'].id}/conversations?status=open&status=pending&limit=2"
    seen, cursor = [], None
    while True:
        r = await client.get(base + (f"&cursor={cursor}" if cursor else ""), headers=MAYA)
        body = r.json()
        seen += [c["number"] for c in body["items"]]
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert seen == [5, 4, 3, 2, 1]  # newest activity first, no duplicates


async def test_detail_by_number_and_uuid(client, world):
    ws = world["ws"]
    r = await client.get(f"/api/w/{ws.id}/conversations/1", headers=MAYA)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["number"] == 1
    [m] = d["messages"]
    assert m["kind"] == "inbound" and m["from"]["email"] == "customer@example.com"
    assert {a["action"] for a in d["activity"]} == {"conversation.created", "message.received"}
    r2 = await client.get(f"/api/w/{ws.id}/conversations/{d['id']}", headers=MAYA)
    assert r2.json()["id"] == d["id"]
    assert (await client.get(f"/api/w/{ws.id}/conversations/999", headers=MAYA)).status_code == 404


async def test_detail_is_workspace_scoped(client, db, world):
    other = await make_workspace(db, owner=world["maya"])
    conv_id = world["convs"][0].id
    r = await client.get(f"/api/w/{other.id}/conversations/{conv_id}", headers=MAYA)
    assert r.status_code == 404


async def test_status_changes(client, world):
    base = f"/api/w/{world['ws'].id}/conversations/4"
    r = await client.post(f"{base}/status", json={"status": "closed"}, headers=MAYA)
    assert r.status_code == 200
    assert r.json()["status"] == "closed" and r.json()["closed_at"] is not None
    r = await client.post(f"{base}/status", json={"status": "open"}, headers=MAYA)
    assert r.json()["closed_at"] is None
    d = (await client.get(base, headers=MAYA)).json()
    changes = [a["data"] for a in d["activity"] if a["action"] == "conversation.status_changed"]
    assert changes == [{"from": "open", "to": "closed"}, {"from": "closed", "to": "open"}]


async def test_snooze_hides_and_wakes(client, db, world):
    ws = world["ws"]
    base = f"/api/w/{ws.id}/conversations"
    until = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    r = await client.post(f"{base}/4/snooze", json={"until": until}, headers=MAYA)
    assert r.status_code == 200

    numbers = lambda body: sorted(c["number"] for c in body["items"])  # noqa: E731
    assert 4 not in numbers((await client.get(base, headers=MAYA)).json())
    assert numbers((await client.get(f"{base}?snoozed=true", headers=MAYA)).json()) == [4]
    counts = (await client.get(f"{base}/counts", headers=MAYA)).json()
    assert counts["snoozed"] == 1 and counts["unassigned"] == 1

    # Time passes...
    conv = world["convs"][3]
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conv.id)
        .values(snoozed_until=datetime.now(UTC) - timedelta(seconds=1))
    )
    assert await conversations.wake_snoozed(db) == 1
    await db.refresh(conv)
    assert conv.snoozed_until is None
    assert 4 in numbers((await client.get(base, headers=MAYA)).json())


async def test_snooze_validation(db, world):
    ctx = ctx_for(db, world["ws"], world["maya"])
    with pytest.raises(Invalid):
        await conversations.snooze(ctx, 4, datetime.now(UTC) - timedelta(minutes=1))
    await conversations.set_status(ctx, 4, ConversationStatus.closed)
    with pytest.raises(Invalid):
        await conversations.snooze(ctx, 4, datetime.now(UTC) + timedelta(hours=1))


async def test_counts(client, world):
    c = (await client.get(f"/api/w/{world['ws'].id}/conversations/counts", headers=MAYA)).json()
    assert {k: c[k] for k in ("mine", "unassigned", "assigned", "open", "pending")} == {
        "mine": 1,
        "unassigned": 2,
        "assigned": 2,
        "open": 4,
        "pending": 1,
    }
    assert c["mailboxes"] == {str(world["support"].id): 3, str(world["sales"].id): 1}


async def test_read_only_scope_cannot_change_status(db, world):
    ctx = ctx_for(db, world["ws"], world["maya"], role=Role.member, scopes={"inbox:read"})
    await conversations.list_conversations(ctx, conversations.ConversationFilter())
    with pytest.raises(Forbidden):
        await conversations.set_status(ctx, 1, ConversationStatus.closed)
