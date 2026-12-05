import pytest

from tests.factories import deliver_email, make_mailbox, make_user, make_workspace

MAYA = {"X-Dev-User": "maya@acme.test"}


@pytest.fixture
async def world(db):
    maya = await make_user(db, "maya@acme.test", "Maya Lopez")
    ws = await make_workspace(db, slug="acme", owner=maya)
    support = await make_mailbox(db, ws, "Support")
    sales = await make_mailbox(db, ws, "Sales")
    await deliver_email(db, support, from_name="Casey <Danger> Customer")
    return dict(ws=ws, support=support, sales=sales)


async def test_crud_scoping_and_search(client, world):
    b = f"/api/w/{world['ws'].id}/saved-replies"
    r = await client.post(
        b, json={"title": "Refunds", "body": "<p>Refunds take 5 days</p>"}, headers=MAYA
    )
    assert r.status_code == 201, r.text
    await client.post(
        b,
        json={
            "title": "Pricing",
            "body": "<p>See pricing</p>",
            "mailbox_id": str(world["sales"].id),
        },
        headers=MAYA,
    )
    titles = lambda resp: [s["title"] for s in resp.json()]  # noqa: E731
    assert titles(await client.get(b, headers=MAYA)) == ["Pricing", "Refunds"]
    assert titles(await client.get(f"{b}?mailbox_id={world['support'].id}", headers=MAYA)) == [
        "Refunds"
    ]
    assert titles(await client.get(f"{b}?mailbox_id={world['sales'].id}", headers=MAYA)) == [
        "Pricing",
        "Refunds",
    ]
    assert titles(await client.get(f"{b}?q=5 days", headers=MAYA)) == ["Refunds"]

    sid = r.json()["id"]
    r = await client.patch(f"{b}/{sid}", json={"title": "Refund policy"}, headers=MAYA)
    assert r.json()["title"] == "Refund policy" and "5 days" in r.json()["body"]
    assert (await client.delete(f"{b}/{sid}", headers=MAYA)).status_code == 204


async def test_body_is_sanitized(client, world):
    b = f"/api/w/{world['ws'].id}/saved-replies"
    r = await client.post(
        b, json={"title": "X", "body": "<p>Hi<script>x</script></p>"}, headers=MAYA
    )
    assert r.json()["body"] == "<p>Hi</p>"


async def test_render_placeholders_escaped(client, world):
    b = f"/api/w/{world['ws'].id}/saved-replies"
    sid = (
        await client.post(
            b,
            json={
                "title": "Greeting",
                "body": "<p>Hi {{customer.first_name}}, {{ user.first_name }} from "
                "{{mailbox.name}} here. {{unknown}}</p>",
            },
            headers=MAYA,
        )
    ).json()["id"]
    r = await client.get(f"{b}/{sid}/render?conversation=1", headers=MAYA)
    assert r.json()["body"] == "<p>Hi Casey, Maya from Support here. {{unknown}}</p>"
