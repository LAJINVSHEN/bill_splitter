"""Paid in even → a payment in Splitwise (one way), and saved connections that last."""

from __future__ import annotations

import httpx
import pytest

from app.core.splitwise_payload import payment_cents, payment_form
from app.integrations.splitwise import HttpSplitwise, SplitwiseAuthError, SplitwiseUnavailable
from tests.conftest import AppUser, Ctx
from tests.test_bills import person
from tests.test_people_splitwise import _connect
from tests.test_user_profiles import shared_bill


async def _setup(ctx: Ctx, *, paid_first: bool = False):  # noqa: ANN202
    alice = await ctx.user("alice")
    me = (await _connect(ctx, alice, "Alice"))["sw"]
    maya_sw = ctx.splitwise.add_account("Maya", last_name="Tan")
    ctx.splitwise.befriend(me, maya_sw)
    maya = await person(ctx, alice, "Maya Tan")
    bill = await shared_bill(ctx, alice, [maya])
    if paid_first:
        await _pay(ctx, alice, bill["id"], maya)
    out = await _send(ctx, alice, bill["id"], maya, maya_sw.id)
    return alice, me, maya, maya_sw, out


async def _send(ctx: Ctx, user: AppUser, bill_id: str, maya: str, sw_id: int) -> dict:
    r = await ctx.client.post(f"/api/bills/{bill_id}/splitwise", headers=user.headers,
                              json={"group_id": 0, "people": [{"person_id": maya, "sw_user_id": sw_id}]})
    assert r.status_code == 200, r.text
    return r.json()


async def _pay(ctx: Ctx, user: AppUser, bill_id: str, who: str, *, undo: bool = False, cents: int | None = None) -> dict:
    url = f"/api/bills/{bill_id}/participants/{who}/settlement"
    r = await (ctx.client.delete(url, headers=user.headers) if undo else ctx.client.post(
        url, headers=user.headers, json={} if cents is None else {"amount_cents": cents}))
    assert r.status_code == 200, r.text
    return r.json()


def _payments(ctx: Ctx) -> list[dict]:
    return [e for e in ctx.splitwise.expenses.values() if e.get("payment")]


async def test_paid_in_even_is_recorded_in_splitwise_and_undo_removes_it(ctx: Ctx) -> None:
    alice, me, maya, maya_sw, bill = await _setup(ctx)
    out = await _pay(ctx, alice, bill["id"], maya)
    assert out["splitwise"]["payments_pending"] == 0 and out["splitwise"]["stale"] is False
    [p] = _payments(ctx)
    assert (p["cost"], p["users__0__user_id"], p["users__0__paid_share"], p["users__0__owed_share"]) == (
        "8.00", maya_sw.id, "8.00", "0.00")
    assert (p["users__1__user_id"], p["users__1__paid_share"], p["users__1__owed_share"]) == (me.id, "0.00", "8.00")
    await _pay(ctx, alice, bill["id"], maya)  # tapping twice records it once
    assert len(_payments(ctx)) == 1
    await _pay(ctx, alice, bill["id"], maya, cents=300)  # a changed amount updates the same payment
    assert [p["cost"] for p in _payments(ctx)] == ["3.00"]

    out = await _pay(ctx, alice, bill["id"], maya, undo=True)
    assert _payments(ctx) == [] and out["splitwise"]["payments_pending"] == 0
    assert bill["splitwise"]["expense_id"] in ctx.splitwise.expenses  # the bill itself stays


async def test_already_paid_goes_along_and_leaves_with_the_bill(ctx: Ctx) -> None:
    alice, _, maya, maya_sw, bill = await _setup(ctx, paid_first=True)
    assert [p["cost"] for p in _payments(ctx)] == ["8.00"] and bill["splitwise"]["payments_pending"] == 0
    await _send(ctx, alice, bill["id"], maya, maya_sw.id)  # updating never pays twice
    assert len(_payments(ctx)) == 1

    r = await ctx.client.put(f"/api/bills/{bill['id']}/participants", headers=alice.headers,
                             json={"person_ids": [str(alice.self_person_id)]})
    assert r.status_code == 409 and r.json()["code"] == "paid_in_splitwise"

    r = await ctx.client.delete(f"/api/bills/{bill['id']}/splitwise?remote=true", headers=alice.headers)
    assert r.status_code == 200 and ctx.splitwise.expenses == {}
    assert next(p for p in r.json()["participants"] if p["person_id"] == maya)["settled_at"]  # still paid in even


async def test_splitwise_down_keeps_paid_in_even_and_records_it_later(ctx: Ctx) -> None:
    alice, _, maya, _, bill = await _setup(ctx)
    ctx.splitwise.fail_next = SplitwiseUnavailable("down")
    out = await _pay(ctx, alice, bill["id"], maya)
    assert out["splitwise"]["payments_pending"] == 1 and _payments(ctx) == []
    assert next(p for p in out["participants"] if p["person_id"] == maya)["settled_at"]

    url = f"/api/bills/{bill['id']}/splitwise/payments"
    ctx.splitwise.fail_next = SplitwiseUnavailable("down")
    assert (await ctx.client.post(url, headers=alice.headers)).status_code == 503
    r = await ctx.client.post(url, headers=alice.headers)
    assert r.status_code == 200 and r.json()["splitwise"]["payments_pending"] == 0 and len(_payments(ctx)) == 1

    # an undo that couldn't reach Splitwise is remembered too
    ctx.splitwise.fail_next = SplitwiseUnavailable("down")
    assert (await _pay(ctx, alice, bill["id"], maya, undo=True))["splitwise"]["payments_pending"] == 1
    await ctx.client.post(url, headers=alice.headers)
    assert _payments(ctx) == []


async def test_a_payment_deleted_in_splitwise_does_not_change_even(ctx: Ctx) -> None:
    alice, _, maya, maya_sw, bill = await _setup(ctx, paid_first=True)
    ctx.splitwise.expenses = {k: v for k, v in ctx.splitwise.expenses.items() if not v.get("payment")}
    got = (await ctx.client.get(f"/api/bills/{bill['id']}", headers=alice.headers)).json()
    assert next(p for p in got["participants"] if p["person_id"] == maya)["settled_at"]
    await _send(ctx, alice, bill["id"], maya, maya_sw.id)  # updating the bill puts it back
    assert len(_payments(ctx)) == 1


async def test_someone_invited_by_email_can_be_marked_paid(ctx: Ctx) -> None:
    alice = await ctx.user("alice")
    await _connect(ctx, alice, "Alice")
    zoe = await person(ctx, alice, "Zoe")
    bill = await shared_bill(ctx, alice, [zoe])
    r = await ctx.client.post(f"/api/bills/{bill['id']}/splitwise", headers=alice.headers, json={
        "people": [{"person_id": zoe, "invite": {"email": "zoe@x.com", "first_name": "Zoe"}}]})
    assert r.status_code == 200, r.text
    assert (await _pay(ctx, alice, bill["id"], zoe))["splitwise"]["payments_pending"] == 0
    assert len(_payments(ctx)) == 1


def test_payment_amounts_go_in_the_bills_own_currency() -> None:
    assert payment_cents(1080, 1080, 800) == 800 and payment_cents(540, 1080, 800) == 400
    assert payment_cents(0, 800, 800) == 0 and payment_cents(5, 0, 0) == 0
    form = payment_form(cents=1200, exponent=0, currency="JPY", group_id=7, from_id=1, to_id=2, when=None, bill="Ramen")
    assert form["cost"] == "1200" and form["payment"] is True and form["group_id"] == 7


@pytest.mark.parametrize("always", [False, True])
async def test_one_stray_refusal_never_costs_the_connection(always: bool) -> None:
    calls = 0

    def answer(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if always or calls == 1:
            return httpx.Response(401, json={"error": "Invalid API request"})
        return httpx.Response(200, json={"user": {"id": 5, "first_name": "Al"}})

    sw = HttpSplitwise("id", "secret", httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    sw.auth_retry_seconds = 0
    if always:
        with pytest.raises(SplitwiseAuthError):
            await sw.current_user("t")
    else:
        assert (await sw.current_user("t")).id == 5
    assert calls == 2
