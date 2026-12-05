import pytest

from app.models import Role
from app.services import tags
from app.services.errors import Conflict, Forbidden, Invalid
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
    ws = await make_workspace(db, slug="acme", owner=maya)
    mb = await make_mailbox(db, ws)
    for _ in range(2):
        await deliver_email(db, mb)
    return dict(maya=maya, ws=ws)


async def test_tag_conversation_creates_tags_on_the_fly(client, world):
    b = f"/api/w/{world['ws'].id}"
    r = await client.post(
        f"{b}/conversations/1/tags", json={"names": ["Billing", " VIP "]}, headers=MAYA
    )
    assert r.status_code == 200, r.text
    assert sorted(t["name"] for t in r.json()["tags"]) == ["billing", "vip"]
    # idempotent
    r = await client.post(f"{b}/conversations/1/tags", json={"names": ["billing"]}, headers=MAYA)
    assert len(r.json()["tags"]) == 2

    await client.post(f"{b}/conversations/2/tags", json={"names": ["billing"]}, headers=MAYA)
    listed = {
        t["name"]: t["conversation_count"]
        for t in (await client.get(f"{b}/tags", headers=MAYA)).json()
    }
    assert listed == {"billing": 2, "vip": 1}

    filtered = (await client.get(f"{b}/conversations?tag=billing", headers=MAYA)).json()
    assert sorted(c["number"] for c in filtered["items"]) == [1, 2]

    r = await client.post(f"{b}/conversations/1/tags/remove", json={"names": ["VIP"]}, headers=MAYA)
    assert [t["name"] for t in r.json()["tags"]] == ["billing"]

    d = (await client.get(f"{b}/conversations/1", headers=MAYA)).json()
    acts = [(a["action"], a["data"]["tags"]) for a in d["activity"] if "tag" in a["action"]]
    assert acts == [("conversation.tagged", ["billing", "vip"]), ("conversation.untagged", ["vip"])]


async def test_tag_admin(client, db, world):
    b = f"/api/w/{world['ws'].id}"
    r = await client.post(f"{b}/tags", json={"name": "Urgent", "color": "red"}, headers=MAYA)
    assert r.status_code == 201 and r.json() == {**r.json(), "name": "urgent", "color": "red"}
    assert (
        await client.post(f"{b}/tags", json={"name": "urgent"}, headers=MAYA)
    ).status_code == 409
    tag_id = r.json()["id"]
    r = await client.patch(f"{b}/tags/{tag_id}", json={"color": "blue"}, headers=MAYA)
    assert r.json()["color"] == "blue"
    assert (
        await client.patch(f"{b}/tags/{tag_id}", json={"color": "neon"}, headers=MAYA)
    ).status_code == 422
    assert (await client.delete(f"{b}/tags/{tag_id}", headers=MAYA)).status_code == 204
    assert (await client.get(f"{b}/tags", headers=MAYA)).json() == []


async def test_members_tag_but_only_admins_manage(db, world):
    sam = await make_user(db, "sam@acme.test")
    await add_member(db, world["ws"], sam, Role.member)
    member = ctx_for(db, world["ws"], sam, role=Role.member)
    conv = await tags.add_tags(member, 1, ["refund"])
    with pytest.raises(Forbidden):
        await tags.delete_tag(member, conv.tags[0].id)
    with pytest.raises(Invalid):
        await tags.add_tags(member, 1, ["  "])
    owner = ctx_for(db, world["ws"], world["maya"])
    other = await tags.create_tag(owner, "other")
    with pytest.raises(Conflict):
        await tags.update_tag(owner, other.id, name="Refund")
