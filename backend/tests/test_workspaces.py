import pytest
from sqlalchemy import select

from app.models import Activity, Conversation, Role
from app.services import workspaces
from app.services.errors import Conflict, Forbidden
from app.services.numbering import next_conversation_number
from tests.factories import add_member, ctx_for, make_mailbox, make_user, make_workspace

MAYA = {"X-Dev-User": "maya@acme.test"}
SAM = {"X-Dev-User": "sam@acme.test"}


async def test_create_and_list_workspaces(client):
    r = await client.post("/api/workspaces", json={"name": "Acme Inc"}, headers=MAYA)
    assert r.status_code == 201
    ws = r.json()
    assert ws["slug"] == "acme-inc" and ws["role"] == "owner"
    assert ws["mcp_send_enabled"] is False

    r = await client.post("/api/workspaces", json={"name": "Acme Inc"}, headers=MAYA)
    assert r.json()["slug"] == "acme-inc-2"

    r = await client.get("/api/workspaces", headers=MAYA)
    assert [w["slug"] for w in r.json()] == ["acme-inc", "acme-inc-2"]
    assert (await client.get("/api/workspaces", headers=SAM)).json() == []


async def test_only_admins_change_settings(client, db):
    ws = (await client.post("/api/workspaces", json={"name": "Acme"}, headers=MAYA)).json()
    sam = await make_user(db, "sam@acme.test", "Sam")
    from app.models import Workspace

    await add_member(db, await db.get(Workspace, ws["id"]), sam, Role.member)

    r = await client.patch(f"/api/w/{ws['id']}", json={"mcp_send_enabled": True}, headers=SAM)
    assert r.status_code == 403
    r = await client.patch(f"/api/w/{ws['id']}", json={"mcp_send_enabled": True}, headers=MAYA)
    assert r.status_code == 200 and r.json()["mcp_send_enabled"] is True


async def test_mailbox_crud_generates_inbound_address(client):
    ws = (await client.post("/api/workspaces", json={"name": "Acme"}, headers=MAYA)).json()
    base = f"/api/w/{ws['id']}/mailboxes"
    r = await client.post(
        base,
        json={"name": "Support", "from_address": "Support@Acme.example.com", "from_name": "Acme"},
        headers=MAYA,
    )
    assert r.status_code == 201, r.text
    mb = r.json()
    assert mb["inbound_address"] == "acme-support@in.dibsinbox.localhost"
    assert mb["from_address"] == "support@acme.example.com"

    r = await client.post(
        base, json={"name": "Support", "from_address": "b@acme.example.com"}, headers=MAYA
    )
    assert r.json()["inbound_address"] == "acme-support-2@in.dibsinbox.localhost"

    r = await client.patch(f"{base}/{mb['id']}", json={"signature": "-- Acme"}, headers=MAYA)
    assert r.json()["signature"] == "-- Acme"
    assert len((await client.get(base, headers=MAYA)).json()) == 2
    assert (await client.delete(f"{base}/{mb['id']}", headers=MAYA)).status_code == 204
    assert len((await client.get(base, headers=MAYA)).json()) == 1


async def test_mailbox_with_conversations_cannot_be_deleted(db):
    maya = await make_user(db)
    ws = await make_workspace(db, owner=maya)
    mb = await make_mailbox(db, ws)
    db.add(
        Conversation(
            workspace_id=ws.id, mailbox_id=mb.id, number=await next_conversation_number(db, ws.id)
        )
    )
    await db.flush()
    from app.services import mailboxes

    with pytest.raises(Conflict):
        await mailboxes.delete_mailbox(ctx_for(db, ws, maya), mb.id)


async def test_role_rules(db):
    owner = await make_user(db, "o@x.test")
    admin = await make_user(db, "a@x.test")
    member = await make_user(db, "m@x.test")
    ws = await make_workspace(db, owner=owner)
    await add_member(db, ws, admin, Role.admin)
    await add_member(db, ws, member, Role.member)

    as_admin = ctx_for(db, ws, admin, role=Role.admin)
    as_member = ctx_for(db, ws, member, role=Role.member)
    as_owner = ctx_for(db, ws, owner, role=Role.owner)

    with pytest.raises(Forbidden):
        await workspaces.change_role(as_member, admin.id, Role.member)
    with pytest.raises(Forbidden):  # admins can't mint owners
        await workspaces.change_role(as_admin, member.id, Role.owner)
    with pytest.raises(Forbidden):  # nor touch owners
        await workspaces.remove_member(as_admin, owner.id)
    with pytest.raises(Conflict):  # last owner can't be demoted
        await workspaces.change_role(as_owner, owner.id, Role.admin)

    await workspaces.change_role(as_admin, member.id, Role.admin)
    await workspaces.change_role(as_owner, member.id, Role.owner)
    await workspaces.change_role(as_owner, owner.id, Role.admin)  # now there's another owner


async def test_removing_member_unassigns_their_conversations(db):
    owner = await make_user(db, "o@x.test")
    sam = await make_user(db, "sam@x.test")
    ws = await make_workspace(db, owner=owner)
    await add_member(db, ws, sam)
    mb = await make_mailbox(db, ws)
    conv = Conversation(
        workspace_id=ws.id,
        mailbox_id=mb.id,
        number=await next_conversation_number(db, ws.id),
        assignee_id=sam.id,
    )
    db.add(conv)
    await db.flush()

    await workspaces.remove_member(ctx_for(db, ws, owner), sam.id)
    await db.refresh(conv)
    assert conv.assignee_id is None
    actions = (
        await db.execute(select(Activity.action).where(Activity.conversation_id == conv.id))
    ).scalars()
    assert list(actions) == ["conversation.unassigned"]


async def test_members_can_leave(db):
    owner = await make_user(db, "o@x.test")
    sam = await make_user(db, "sam@x.test")
    ws = await make_workspace(db, owner=owner)
    await add_member(db, ws, sam)
    await workspaces.remove_member(ctx_for(db, ws, sam, role=Role.member), sam.id)
    assert not await workspaces.is_member(ctx_for(db, ws, owner), sam.id)


async def test_invite_flow_sends_email_after_commit_and_joins_on_sign_in(client, db, outbox):
    ws = (await client.post("/api/workspaces", json={"name": "Acme"}, headers=MAYA)).json()
    r = await client.post(
        f"/api/w/{ws['id']}/invites",
        json={"email": "New@Acme.example.com", "role": "admin"},
        headers=MAYA,
    )
    assert r.status_code == 201, r.text
    assert r.json()["email"] == "new@acme.example.com"
    [mail] = outbox.sent
    assert mail.to[0].email == "new@acme.example.com"
    assert "invited you to Acme" in mail.subject

    r = await client.get(f"/api/w/{ws['id']}/invites", headers=MAYA)
    assert len(r.json()) == 1

    newbie = await make_user(db, "new@acme.example.com", "Newbie")
    joined = await workspaces.accept_pending_invites(db, newbie)
    assert [str(j) for j in joined] == [ws["id"]]
    r = await client.get("/api/workspaces", headers={"X-Dev-User": "new@acme.example.com"})
    assert r.json()[0]["role"] == "admin"
    assert (await client.get(f"/api/w/{ws['id']}/invites", headers=MAYA)).json() == []

    r = await client.post(
        f"/api/w/{ws['id']}/invites", json={"email": "new@acme.example.com"}, headers=MAYA
    )
    assert r.status_code == 409


async def test_member_list(client, db):
    ws = (await client.post("/api/workspaces", json={"name": "Acme"}, headers=MAYA)).json()
    r = await client.get(f"/api/w/{ws['id']}/members", headers=MAYA)
    [m] = r.json()
    assert m["role"] == "owner" and m["user"]["email"] == "maya@acme.test"
