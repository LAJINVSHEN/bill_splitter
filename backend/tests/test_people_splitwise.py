"""Streamlined people (one request, one accept; personal friend links) and Splitwise (connect
once, send a bill as exact shares, Splitwise owns it after, and even always has a way back)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from app.core.splitwise_payload import PayloadError, Share, Who, amount, expense_form
from app.integrations.splitwise import SplitwiseUnavailable
from tests.conftest import AppUser, Ctx
from tests.test_bills import person
from tests.test_user_profiles import _mailbox, befriend, shared_bill


async def _people(ctx: Ctx, user: AppUser) -> list[dict]:
    return (await ctx.client.get("/api/people", headers=user.headers)).json()["items"]


# ---------------------------------------------------------------------------- one request, one accept
async def test_a_request_carrying_a_placeholder_links_it_on_accept(ctx: Ctx) -> None:
    alice, maya = await ctx.user("alice"), await ctx.user("maya")
    old = await person(ctx, alice, "Maya")
    bill = await shared_bill(ctx, alice, [old])
    r = await ctx.client.post("/api/friends/requests", headers=alice.headers,
                              json={"identifier": "maya@test.local", "person_id": old})
    assert r.status_code == 202 and r.json() == {"status": "sent"}
    # still a placeholder, shown as asked (what alice typed)
    mine = next(p for p in await _people(ctx, alice) if p["id"] == old)
    assert mine["pending_link_to"] == "maya@test.local" and mine["account_id"] is None

    req = next(x for x in (await _mailbox(ctx, maya))["requests"] if x["kind"] == "friend_request")
    assert req["bill_count"] == 1
    assert (await ctx.client.post(f"/api/friends/requests/{req['id']}/accept", headers=maya.headers)).status_code == 204

    linked = [p for p in await _people(ctx, alice) if p["account_id"] == str(maya.id)]
    assert [p["id"] for p in linked] == [old]  # no second "Maya"
    seen = await ctx.client.get(f"/api/bills/{bill['id']}", headers=maya.headers)
    assert seen.status_code == 200 and seen.json()["my_person_id"] == old


async def test_the_receiver_can_name_their_own_placeholder_and_gets_a_guess(ctx: Ctx) -> None:
    alice, bob = await ctx.user("alice"), await ctx.user("bob")
    bobs_alice = await person(ctx, bob, "Alice")
    await ctx.client.post("/api/friends/requests", headers=alice.headers, json={"identifier": "bob"})
    req = next(x for x in (await _mailbox(ctx, bob))["requests"] if x["kind"] == "friend_request")
    assert req["guess"]["person_id"] == bobs_alice
    r = await ctx.client.post(f"/api/friends/requests/{req['id']}/accept", headers=bob.headers,
                              json={"person_id": bobs_alice})
    assert r.status_code == 204, r.text
    linked = [p for p in await _people(ctx, bob) if p["account_id"] == str(alice.id)]
    assert [p["id"] for p in linked] == [bobs_alice]


async def test_rename_on_accept_takes_their_account_name(ctx: Ctx) -> None:
    alice, maya = await ctx.user("alice"), await ctx.user("maya")
    temp = await person(ctx, alice, "Maya Tan Typed")
    await ctx.client.post("/api/friends/requests", headers=alice.headers,
                          json={"identifier": "maya", "person_id": temp, "rename_on_accept": True})
    req = (await _mailbox(ctx, maya))["requests"][0]
    await ctx.client.post(f"/api/friends/requests/{req['id']}/accept", headers=maya.headers)
    assert next(p for p in await _people(ctx, alice) if p["id"] == temp)["name"] == "Maya"


async def test_someone_elses_placeholder_is_ignored_and_take_back_cancels_the_request(ctx: Ctx) -> None:
    alice, bob, cat = await ctx.user("alice"), await ctx.user("bob"), await ctx.user("cat")
    cats = await person(ctx, cat, "Not yours")
    mine = await person(ctx, alice, "Bob")
    await ctx.client.post("/api/friends/requests", headers=alice.headers, json={"identifier": "bob", "person_id": cats})
    req = (await _mailbox(ctx, bob))["requests"][0]
    assert req["bill_count"] is None
    await ctx.client.post(f"/api/friends/requests/{req['id']}/decline", headers=bob.headers)

    await ctx.sql("UPDATE friendships SET responded_at = now() - interval '31 days' WHERE status = 'declined'")
    await ctx.client.post("/api/friends/requests", headers=alice.headers, json={"identifier": "bob", "person_id": mine})
    assert (await ctx.client.delete(f"/api/people/{mine}/link", headers=alice.headers)).status_code == 204
    assert (await _mailbox(ctx, bob))["requests"] == []


# ---------------------------------------------------------------------------- friend links
async def test_friend_link_makes_friends_at_once_and_can_take_a_placeholder(ctx: Ctx) -> None:
    alice, maya = await ctx.user("alice"), await ctx.user("maya")
    token = (await ctx.client.get("/api/me/friend-link", headers=alice.headers)).json()["token"]
    assert (await ctx.client.get("/api/me/friend-link", headers=alice.headers)).json()["token"] == token
    assert (await ctx.client.get(f"/api/friend-links/{token}", headers=alice.headers)).json()["status"] == "self"

    mayas_alice = await person(ctx, maya, "Alice")
    view = (await ctx.client.get(f"/api/friend-links/{token}", headers=maya.headers)).json()
    assert view["status"] == "can_add" and view["guess"]["person_id"] == mayas_alice
    r = await ctx.client.post(f"/api/friend-links/{token}/accept", headers=maya.headers,
                              json={"person_id": mayas_alice})
    assert r.status_code == 204, r.text
    assert (await ctx.client.get(f"/api/friend-links/{token}", headers=maya.headers)).json()["status"] == "friends"
    assert [p["id"] for p in await _people(ctx, maya) if p["account_id"] == str(alice.id)] == [mayas_alice]
    assert any(p["account_id"] == str(maya.id) for p in await _people(ctx, alice))
    update = (await _mailbox(ctx, alice))["updates"][0]
    assert update["kind"] == "friend_accepted" and update["data"] == {"via": "link"}

    new = (await ctx.client.post("/api/me/friend-link/reset", headers=alice.headers)).json()["token"]
    assert new != token
    assert (await ctx.client.get(f"/api/friend-links/{token}", headers=maya.headers)).status_code == 404


async def test_friend_link_answers_a_waiting_request_and_respects_blocks(ctx: Ctx) -> None:
    alice, bob, cat = await ctx.user("alice"), await ctx.user("bob"), await ctx.user("cat")
    token = (await ctx.client.get("/api/me/friend-link", headers=alice.headers)).json()["token"]
    bobs = await person(ctx, bob, "Ali")
    await ctx.client.post("/api/friends/requests", headers=bob.headers, json={"identifier": "alice", "person_id": bobs})
    assert (await ctx.client.post(f"/api/friend-links/{token}/accept", headers=bob.headers)).status_code == 204
    assert [p["id"] for p in await _people(ctx, bob) if p["account_id"] == str(alice.id)] == [bobs]
    assert (await _mailbox(ctx, alice))["requests"] == []

    await befriend(ctx, cat, alice)
    await ctx.client.post(f"/api/friends/{alice.id}/block", headers=cat.headers)
    assert (await ctx.client.get(f"/api/friend-links/{token}", headers=cat.headers)).status_code == 404
    assert (await ctx.client.post(f"/api/friend-links/{token}/accept", headers=cat.headers)).status_code == 404


# ---------------------------------------------------------------------------- payload (pure)
def test_payload_carries_exact_shares_and_refuses_what_doesnt_add_up() -> None:
    me, maya = Who(user_id=1), Who(user_id=2)
    form = expense_form(cost_cents=1601, exponent=2, currency="SGD", description="Dinner", when=None, group_id=0,
                        shares=[Share(me, 1601, 801), Share(maya, 0, 500), Share(maya, 0, 300)], notes="x")
    assert form["cost"] == "16.01" and form["group_id"] == 0
    assert (form["users__0__user_id"], form["users__0__paid_share"], form["users__0__owed_share"]) == (1, "16.01", "8.01")
    assert (form["users__1__user_id"], form["users__1__owed_share"]) == (2, "8.00")  # two rows, one person
    assert "users__2__user_id" not in form
    assert amount(1200, 0) == "1200" and amount(5, 2) == "0.05"
    for bad in ([Share(me, 1601, 800)], [Share(me, 1600, 1601)]):
        try:
            expense_form(cost_cents=1601, exponent=2, currency="SGD", description="D", when=None, group_id=0,
                         shares=bad, notes=None)
        except PayloadError as exc:
            assert exc.code == "splitwise_mismatch"
        else:
            raise AssertionError("should refuse")


# ---------------------------------------------------------------------------- Splitwise
async def _connect(ctx: Ctx, user: AppUser, first: str, *, next_path: str = "/account") -> dict:
    sw_user = ctx.splitwise.add_account(first, email=f"{user.username}@sw.example")
    r = await ctx.client.post("/api/me/splitwise/authorize", headers=user.headers, json={"next": next_path})
    assert r.status_code == 200, r.text
    state = parse_qs(urlsplit(r.json()["url"]).query)["state"][0]
    r = await ctx.client.post("/api/me/splitwise/connect", headers=user.headers,
                              json={"code": f"code-{sw_user.id}", "state": state})
    assert r.status_code == 200, r.text
    return {"sw": sw_user, "out": r.json()}


async def test_connect_once_and_state_is_single_use_and_per_account(ctx: Ctx) -> None:
    alice, bob = await ctx.user("alice"), await ctx.user("bob")
    assert (await ctx.client.get("/api/me/splitwise", headers=alice.headers)).json() == {
        "enabled": True, "connected": False, "name": None, "email": None, "needs_reconnect": False}
    done = await _connect(ctx, alice, "Alice", next_path="/bills/x/summary")
    assert done["out"]["next"] == "/bills/x/summary" and done["out"]["status"]["name"] == "Alice"

    r = await ctx.client.post("/api/me/splitwise/authorize", headers=alice.headers, json={"next": "https://evil.example"})
    state = parse_qs(urlsplit(r.json()["url"]).query)["state"][0]
    bad = await ctx.client.post("/api/me/splitwise/connect", headers=bob.headers, json={"code": "c", "state": state})
    assert bad.status_code == 400 and bad.json()["code"] == "splitwise_state"
    again = await ctx.client.post("/api/me/splitwise/connect", headers=alice.headers,
                                  json={"code": f"code-{done['sw'].id}", "state": state})
    assert again.json()["next"] == "/account"  # off-site next is ignored
    reuse = await ctx.client.post("/api/me/splitwise/connect", headers=alice.headers,
                                  json={"code": f"code-{done['sw'].id}", "state": state})
    assert reuse.status_code == 400

    assert (await ctx.client.delete("/api/me/splitwise", headers=alice.headers)).status_code == 204
    assert (await ctx.client.get("/api/me/splitwise", headers=alice.headers)).json()["connected"] is False


async def test_send_a_bill_then_splitwise_owns_its_balance(ctx: Ctx) -> None:
    alice = await ctx.user("alice")
    me = (await _connect(ctx, alice, "Alice"))["sw"]
    maya_sw = ctx.splitwise.add_account("Maya", last_name="Tan")
    ctx.splitwise.befriend(me, maya_sw)
    maya = await person(ctx, alice, "Maya Tan")
    bill = await shared_bill(ctx, alice, [maya])

    plan = (await ctx.client.get(f"/api/bills/{bill['id']}/splitwise", headers=alice.headers)).json()
    assert plan["ready"] is True and plan["suggested_group_id"] == 0
    rows = {p["name"]: p for p in plan["people"]}
    assert rows["Alice"]["how"] == "you" and rows["Maya Tan"]["match"]["id"] == maya_sw.id
    assert rows["Maya Tan"]["how"] == "name"

    before = (await ctx.client.get("/api/me/summary", headers=alice.headers)).json()
    assert before["home"]["owed_to_me_cents"] == 800
    r = await ctx.client.post(f"/api/bills/{bill['id']}/splitwise", headers=alice.headers,
                              json={"group_id": 0, "people": [{"person_id": maya, "sw_user_id": maya_sw.id}]})
    assert r.status_code == 200, r.text
    state = r.json()["splitwise"]
    assert state["stale"] is False and state["group_id"] is None
    form = ctx.splitwise.expenses[state["expense_id"]]
    assert form["cost"] == "16.00" and form["users__0__paid_share"] == "16.00"
    assert {form["users__0__owed_share"], form["users__1__owed_share"]} == {"8.00"}
    assert "Noodles" in form["details"]

    after = (await ctx.client.get("/api/me/summary", headers=alice.headers)).json()
    assert after["home"]["owed_to_me_cents"] == 0  # Splitwise owns it now
    paid = await ctx.client.post(f"/api/bills/{bill['id']}/participants/{maya}/settlement", headers=alice.headers)
    assert paid.status_code == 409 and paid.json()["code"] == "in_splitwise"
    listed = (await ctx.client.get("/api/bills", headers=alice.headers)).json()["items"][0]
    assert listed["in_splitwise"] is True and listed["unsettled_count"] == 0

    # the match is remembered
    again = (await ctx.client.get(f"/api/bills/{bill['id']}/splitwise", headers=alice.headers)).json()
    assert next(p for p in again["people"] if p["name"] == "Maya Tan")["how"] == "saved"

    # an edit makes it stale; sending again updates the same expense
    await ctx.client.patch(f"/api/bills/{bill['id']}", headers=alice.headers, json={"title": "Dinner at Ah Mei"})
    assert (await ctx.client.get(f"/api/bills/{bill['id']}", headers=alice.headers)).json()["splitwise"]["stale"] is True
    r = await ctx.client.post(f"/api/bills/{bill['id']}/splitwise", headers=alice.headers,
                              json={"people": [{"person_id": maya, "sw_user_id": maya_sw.id}]})
    assert r.json()["splitwise"]["expense_id"] == state["expense_id"] and r.json()["splitwise"]["stale"] is False
    assert ctx.splitwise.expenses[state["expense_id"]]["description"] == "Dinner at Ah Mei"
    assert ctx.splitwise.calls.count("create_expense") == 1

    # back to even, deleting the Splitwise copy
    r = await ctx.client.delete(f"/api/bills/{bill['id']}/splitwise?remote=true", headers=alice.headers)
    assert r.status_code == 200 and r.json()["splitwise"] is None
    assert state["expense_id"] not in ctx.splitwise.expenses
    assert (await ctx.client.get("/api/me/summary", headers=alice.headers)).json()["home"]["owed_to_me_cents"] == 800


async def test_group_send_adds_missing_members_and_remembers_the_group(ctx: Ctx) -> None:
    alice = await ctx.user("alice")
    me = (await _connect(ctx, alice, "Alice"))["sw"]
    ben_sw = ctx.splitwise.add_account("Ben")
    ctx.splitwise.befriend(me, ben_sw)
    trip = ctx.splitwise.add_group("Ski trip", [me])
    ben = await person(ctx, alice, "Ben")
    r = await ctx.client.post("/api/groups", headers=alice.headers, json={"name": "Crew", "person_ids": [ben]})
    assert r.status_code == 201, r.text
    bill = await shared_bill(ctx, alice, [ben])
    url = f"/api/bills/{bill['id']}/splitwise"
    body = {"group_id": trip.id, "people": [{"person_id": ben, "sw_user_id": ben_sw.id}]}

    r = await ctx.client.post(url, headers=alice.headers, json=body)
    assert r.status_code == 409 and r.json()["code"] == "splitwise_not_in_group" and r.json()["names"] == ["Ben"]
    r = await ctx.client.post(url, headers=alice.headers, json={**body, "add_to_group": True})
    assert r.status_code == 200, r.text
    assert r.json()["splitwise"]["group_id"] == trip.id
    assert ctx.splitwise.expenses[r.json()["splitwise"]["expense_id"]]["group_id"] == trip.id

    second = await shared_bill(ctx, alice, [ben])
    plan = (await ctx.client.get(f"/api/bills/{second['id']}/splitwise", headers=alice.headers)).json()
    assert plan["suggested_group_id"] == trip.id  # remembered on the even group "Crew"


async def test_everyone_must_be_matched_and_invites_go_by_email(ctx: Ctx) -> None:
    alice = await ctx.user("alice")
    await _connect(ctx, alice, "Alice")
    zoe = await person(ctx, alice, "Zoe")
    bill = await shared_bill(ctx, alice, [zoe])
    url = f"/api/bills/{bill['id']}/splitwise"
    r = await ctx.client.post(url, headers=alice.headers, json={"people": []})
    assert r.status_code == 409 and r.json()["code"] == "splitwise_unmatched" and r.json()["names"] == ["Zoe"]
    r = await ctx.client.post(url, headers=alice.headers, json={"people": [
        {"person_id": zoe, "invite": {"email": "zoe@example.com", "first_name": "Zoe"}}]})
    assert r.status_code == 200, r.text
    form = ctx.splitwise.expenses[r.json()["splitwise"]["expense_id"]]
    assert form["users__1__email"] == "zoe@example.com" and form["users__1__owed_share"] == "8.00"


async def test_splitwise_failures_leave_the_bill_in_even(ctx: Ctx) -> None:
    alice = await ctx.user("alice")
    me = (await _connect(ctx, alice, "Alice"))["sw"]
    maya_sw = ctx.splitwise.add_account("Maya")
    ctx.splitwise.befriend(me, maya_sw)
    maya = await person(ctx, alice, "Maya")
    bill = await shared_bill(ctx, alice, [maya])
    url = f"/api/bills/{bill['id']}/splitwise"
    body = {"people": [{"person_id": maya, "sw_user_id": maya_sw.id}]}

    ctx.splitwise.fail_next = SplitwiseUnavailable("down")
    r = await ctx.client.post(url, headers=alice.headers, json=body)
    assert r.status_code == 503 and r.json()["code"] == "splitwise_unavailable"
    assert (await ctx.client.get(f"/api/bills/{bill['id']}", headers=alice.headers)).json()["splitwise"] is None

    ctx.splitwise.revoked.add(f"tok-{me.id}")
    r = await ctx.client.post(url, headers=alice.headers, json=body)
    assert r.status_code == 409 and r.json()["code"] == "splitwise_reconnect"
    assert (await ctx.client.get("/api/me/splitwise", headers=alice.headers)).json()["needs_reconnect"] is True
    plan = (await ctx.client.get(url, headers=alice.headers)).json()
    assert plan["ready"] is False and plan["status"]["needs_reconnect"] is True
    assert (await ctx.client.get("/api/me/summary", headers=alice.headers)).json()["home"]["owed_to_me_cents"] == 800

    # sent earlier, Splitwise gone: "track in even" works without Splitwise at all
    await ctx.sql("UPDATE bills SET splitwise_expense_id = 1, splitwise_version = version WHERE id = :id", id=bill["id"])
    r = await ctx.client.delete(url, headers=alice.headers)
    assert r.status_code == 200 and r.json()["splitwise"] is None


async def test_not_ready_bills_and_members_cant_send(ctx: Ctx) -> None:
    alice, maya = await ctx.user("alice"), await ctx.user("maya")
    await _connect(ctx, alice, "Alice")
    friend = await befriend(ctx, alice, maya)
    draft = await shared_bill(ctx, alice, [friend], complete=False)
    plan = (await ctx.client.get(f"/api/bills/{draft['id']}/splitwise", headers=alice.headers)).json()
    assert plan["ready"] is False and "Finish the bill" in plan["problem"]
    r = await ctx.client.get(f"/api/bills/{draft['id']}/splitwise", headers=maya.headers)
    assert r.status_code == 403 and r.json()["code"] == "owner_only"


def test_names_only_match_when_surely_the_same_person() -> None:
    from app.services.friends import same_person

    assert same_person("Maya", "maya  ")
    assert same_person("Ben", "Ben Lim") and same_person("Ben Lim", "ben")
    assert not same_person("Maya Lim", "Maya Tan")
    assert not same_person("", "Maya")


async def test_a_different_surname_is_not_matched_on_splitwise(ctx: Ctx) -> None:
    alice = await ctx.user("alice")
    me = (await _connect(ctx, alice, "Alice"))["sw"]
    ctx.splitwise.befriend(me, ctx.splitwise.add_account("Maya", last_name="Tan"))
    ctx.splitwise.befriend(me, ctx.splitwise.add_account("Ben", last_name="Lim"))
    lim, ben = await person(ctx, alice, "Maya Lim"), await person(ctx, alice, "Ben")
    bill = await shared_bill(ctx, alice, [lim, ben])
    rows = {p["person_id"]: p for p in (await ctx.client.get(f"/api/bills/{bill['id']}/splitwise",
                                                             headers=alice.headers)).json()["people"]}
    assert rows[lim]["match"] is None
    assert rows[ben]["match"]["name"] == "Ben Lim" and rows[ben]["how"] == "name"


async def test_friend_link_owner_keeps_one_entry_when_a_placeholder_has_the_same_full_name(ctx: Ctx) -> None:
    alice, tom = await ctx.user("alice"), await ctx.user("tom")
    await ctx.sql("UPDATE profiles SET display_name = 'Tomás Silva' WHERE username = 'tom'")
    same = await person(ctx, alice, "Tomás  Silva")
    await person(ctx, alice, "Tomás")  # a first name alone never counts
    token = (await ctx.client.get("/api/me/friend-link", headers=alice.headers)).json()["token"]
    assert (await ctx.client.post(f"/api/friend-links/{token}/accept", headers=tom.headers)).status_code == 204
    linked = [p for p in await _people(ctx, alice) if p["account_id"] == str(tom.id)]
    assert [p["id"] for p in linked] == [same]
    update = (await _mailbox(ctx, alice))["updates"][0]
    assert update["data"] == {"via": "link", "person_name": "Tomás Silva"}


async def test_no_group_is_suggested_when_only_you_are_matched(ctx: Ctx) -> None:
    alice = await ctx.user("alice")
    me = (await _connect(ctx, alice, "Alice"))["sw"]
    ctx.splitwise.add_group("Hotpot", [me])
    zoe = await person(ctx, alice, "Zoe")
    bill = await shared_bill(ctx, alice, [zoe])
    plan = (await ctx.client.get(f"/api/bills/{bill['id']}/splitwise", headers=alice.headers)).json()
    assert plan["suggested_group_id"] == 0
