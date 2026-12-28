"""Splitwise: connect once, then send a finished bill as one exact expense.

Fallback first. Splitwise is someone else's API, so even never depends on it:
- not configured → ``enabled: false`` and the app shows nothing;
- down / rate limited → "nothing was sent", and the bill stays in even;
- token refused → the connection is marked "reconnect" and nothing else changes;
- a bill in Splitwise can always go back to being tracked in even (``unlink``), with or
  without deleting the Splitwise copy.
Once a bill is in Splitwise, Splitwise owns its balance: even's settle-up leaves it out.

Payments go one way, even → Splitwise. "Paid" on a sent bill is recorded there as a payment, and
undoing it removes that payment. Payments made in Splitwise are never read back: they are between
people (and rerouted by "simplify debts"), not for a bill. even is saved first, so a mark is never
lost; whatever Splitwise couldn't take shows as ``payments_pending`` until it's sent.
"""

from __future__ import annotations

import logging
import secrets
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.currencies import exponent
from app.core.splitwise_payload import PayloadError, PersonLines, Share, Who, details, expense_form, payment_form
from app.errors import AppError, BadRequest, Conflict
from app.integrations.splitwise import (
    SplitwiseAuthError,
    SplitwiseClient,
    SplitwiseError,
    SplitwiseRejected,
    SplitwiseUnavailable,
    SwGroup,
    SwUser,
)
from app.middleware.auth import CurrentUser
from app.models import (
    Bill,
    Group,
    GroupMember,
    PaymentClaim,
    Profile,
    SplitwiseConnection,
    SplitwiseOAuthState,
    SplitwisePerson,
)
from app.schemas.bills import BillOut
from app.schemas.splitwise import (
    SplitwiseConnectOut,
    SplitwisePersonPlan,
    SplitwisePlanOut,
    SplitwiseSendIn,
    SplitwiseStatusOut,
    SwGroupOut,
    SwUserOut,
)
from app.services import bills as bills_svc
from app.services.friends import same_person
from app.services.split_view import effective_payer, split_out

logger = logging.getLogger(__name__)

STATE_TTL = timedelta(minutes=10)
DIRECTORY_TTL = 300.0  # seconds: friends and groups change rarely; a send always checks live
_directory: dict[UUID, tuple[float, list[SwUser], list[SwGroup]]] = {}


def _now() -> datetime:
    return datetime.now(UTC)


def _norm(name: str) -> str:
    return " ".join(name.split()).casefold()


class SplitwiseDown(AppError):
    def __init__(self) -> None:
        super().__init__(503, "splitwise_unavailable",
                         "Splitwise isn't answering right now. Nothing was sent, and the bill stays in even. "
                         "Try again in a minute.")


def _off() -> Conflict:
    return Conflict("splitwise_off", "Splitwise isn't set up on this server.")


def _client(client: SplitwiseClient | None) -> SplitwiseClient:
    if client is None:
        raise _off()
    return client


# ---------------------------------------------------------------------------- tokens
def _fernet(settings: Settings) -> Fernet:
    return Fernet(settings.splitwise_fernet_key)


def _seal(settings: Settings, token: str) -> str:
    return _fernet(settings).encrypt(token.encode()).decode()


def _open(settings: Settings, sealed: str) -> str | None:
    try:
        return _fernet(settings).decrypt(sealed.encode()).decode()
    except InvalidToken:  # the key changed: same as a revoked token
        return None


def _user_out(u: SwUser) -> SwUserOut:
    return SwUserOut(id=u.id, name=u.name, email=u.email)


def _status(settings: Settings, client: SplitwiseClient | None, conn: SplitwiseConnection | None) -> SplitwiseStatusOut:
    if client is None:
        return SplitwiseStatusOut(enabled=False, connected=False)
    if conn is None:
        return SplitwiseStatusOut(enabled=True, connected=False)
    return SplitwiseStatusOut(enabled=True, connected=True, name=conn.sw_name, email=conn.sw_email,
                              needs_reconnect=conn.needs_reconnect_at is not None)


async def status(db: AsyncSession, settings: Settings, client: SplitwiseClient | None,
                 user: CurrentUser) -> SplitwiseStatusOut:
    return _status(settings, client, await db.get(SplitwiseConnection, user.id))


async def _session(db: AsyncSession, settings: Settings, user: CurrentUser) -> tuple[SplitwiseConnection, str]:
    conn = await db.get(SplitwiseConnection, user.id)
    if conn is None:
        raise Conflict("splitwise_not_connected", "Connect Splitwise first.")
    token = _open(settings, conn.token_enc)
    if conn.needs_reconnect_at is not None or token is None:
        raise Conflict("splitwise_reconnect", "Splitwise needs you to connect again. Nothing was sent.")
    return conn, token


async def _guard(db: AsyncSession, conn: SplitwiseConnection, call):  # noqa: ANN001, ANN202 - awaitable passthrough
    """Run one Splitwise call; turn its failures into our errors (never Splitwise's words alone)."""
    profile_id = conn.profile_id  # read now: a rollback below expires it
    try:
        return await call
    except SplitwiseAuthError:
        await db.rollback()
        fresh = await db.get(SplitwiseConnection, profile_id)
        if fresh is not None:
            fresh.needs_reconnect_at = _now()
            await db.commit()
        _directory.pop(profile_id, None)
        raise Conflict("splitwise_reconnect", "Splitwise signed even out. Connect again; nothing was sent.") from None
    except SplitwiseUnavailable:
        raise SplitwiseDown() from None
    except SplitwiseRejected as exc:
        raise Conflict("splitwise_rejected", f"Splitwise didn't take it: {str(exc)[:200]}") from None


# ---------------------------------------------------------------------------- connect / disconnect
async def authorize(db: AsyncSession, settings: Settings, client: SplitwiseClient | None, user: CurrentUser,
                    next_path: str) -> str:
    """A single-use state for this account, and Splitwise's own sign-in page to send the browser to."""
    sw = _client(client)
    await db.execute(delete(SplitwiseOAuthState).where(SplitwiseOAuthState.profile_id == user.id,
                                                       SplitwiseOAuthState.expires_at < _now()))
    nonce = secrets.token_urlsafe(24)
    db.add(SplitwiseOAuthState(nonce=nonce, profile_id=user.id, next=next_path, expires_at=_now() + STATE_TTL))
    await db.commit()
    return sw.authorize_url(settings.splitwise_callback, nonce)


async def connect(db: AsyncSession, settings: Settings, client: SplitwiseClient | None, user: CurrentUser,
                  code: str, state: str) -> SplitwiseConnectOut:
    sw = _client(client)
    row = await db.scalar(select(SplitwiseOAuthState).where(SplitwiseOAuthState.nonce == state).with_for_update())
    if row is None or row.profile_id != user.id or row.expires_at < _now():
        raise BadRequest("splitwise_state", "That Splitwise sign-in expired or wasn't started here. Try connecting again.")
    next_path = row.next
    await db.delete(row)
    await db.commit()  # single use, even if what follows fails
    step = "code exchange"
    try:
        token = await sw.exchange_code(code, settings.splitwise_callback)
        step = "get_current_user"
        me = await sw.current_user(token.access_token)
    except SplitwiseUnavailable:
        raise SplitwiseDown() from None
    except (SplitwiseAuthError, SplitwiseRejected) as exc:
        logger.warning("splitwise connect refused at %s (redirect_uri=%s): %s", step, settings.splitwise_callback, exc)
        raise BadRequest("splitwise_denied", "Splitwise didn't let even in. Try connecting again.") from None
    conn = await db.get(SplitwiseConnection, user.id, with_for_update=True)
    if conn is None:
        conn = SplitwiseConnection(profile_id=user.id, sw_user_id=me.id, sw_name=me.name, sw_email=me.email,
                                   token_enc=_seal(settings, token.access_token))
        db.add(conn)
    else:
        if conn.sw_user_id != me.id:  # a different Splitwise account: old matches don't apply
            await db.execute(delete(SplitwisePerson).where(SplitwisePerson.owner_id == user.id))
            await _forget_groups(db, user.id)
        conn.sw_user_id, conn.sw_name, conn.sw_email = me.id, me.name, me.email
        conn.token_enc, conn.connected_at, conn.needs_reconnect_at = _seal(settings, token.access_token), _now(), None
    await db.commit()
    _directory.pop(user.id, None)
    return SplitwiseConnectOut(status=_status(settings, client, conn), next=next_path)


async def _forget_groups(db: AsyncSession, owner_id: UUID) -> None:
    for g in (await db.scalars(select(Group).where(Group.owner_id == owner_id,
                                                   Group.splitwise_group_id.is_not(None)))).all():
        g.splitwise_group_id = None


async def disconnect(db: AsyncSession, user: CurrentUser) -> None:
    """Forget the token and every match. Bills already in Splitwise stay there (and say so)."""
    await db.execute(delete(SplitwisePerson).where(SplitwisePerson.owner_id == user.id))
    await db.execute(delete(SplitwiseOAuthState).where(SplitwiseOAuthState.profile_id == user.id))
    await db.execute(delete(SplitwiseConnection).where(SplitwiseConnection.profile_id == user.id))
    await _forget_groups(db, user.id)
    await db.commit()
    _directory.pop(user.id, None)


# ---------------------------------------------------------------------------- matching
async def _lookup(db: AsyncSession, client: SplitwiseClient, conn: SplitwiseConnection, token: str,
                  *, fresh: bool = False) -> tuple[list[SwUser], list[SwGroup]]:
    hit = _directory.get(conn.profile_id)
    if hit and not fresh and hit[0] > time.monotonic():
        return hit[1], hit[2]
    friends = await _guard(db, conn, client.friends(token))
    groups = await _guard(db, conn, client.groups(token))
    _directory[conn.profile_id] = (time.monotonic() + DIRECTORY_TTL, friends, groups)
    return friends, groups


def _by_name(known: dict[int, SwUser], name: str) -> SwUser | None:
    """A unique, sure match by name (see ``same_person``); anything doubtful is left for a tap."""
    hits = [u for u in known.values() if _norm(u.name) == _norm(name)] or         [u for u in known.values() if same_person(u.name, name)]
    return hits[0] if len(hits) == 1 else None


async def _not_ready(db: AsyncSession, bill: Bill) -> str | None:
    split = split_out(bill)
    if bill.status != "complete":
        return "Finish the bill first, then add it to Splitwise."
    if not split.is_complete or split.payer_person_id is None:
        return "Everything needs someone before it can go to Splitwise."
    if (bill.grand_total_cents or 0) <= 0:
        return "There's nothing to split yet."
    if exponent(bill.currency) > 2:
        return f"Splitwise can't take {bill.currency} amounts."
    claimed = await db.scalar(select(PaymentClaim.id).where(PaymentClaim.bill_id == bill.id,
                                                            PaymentClaim.status == "claimed").limit(1))
    if claimed is not None:
        return "Someone said they've paid. Confirm it (or say not yet) in your Mailbox first."
    return None


async def plan(db: AsyncSession, settings: Settings, client: SplitwiseClient | None, user: CurrentUser,
               bill_id: UUID) -> SplitwisePlanOut:
    bill = await bills_svc.load_bill(db, user, bill_id, owner_only=True)
    conn = await db.get(SplitwiseConnection, user.id)
    state = _status(settings, client, conn)
    if not state.connected or state.needs_reconnect or client is None or conn is None:
        return SplitwisePlanOut(status=state, ready=False)
    _, token = await _session(db, settings, user)
    friends, groups = await _lookup(db, client, conn, token)
    me = SwUser(id=conn.sw_user_id, first_name=conn.sw_name, email=conn.sw_email)
    known: dict[int, SwUser] = {u.id: u for u in friends}
    for g in groups:
        for m in g.members:
            known.setdefault(m.id, m)
    known.pop(me.id, None)

    saved = dict((await db.execute(select(SplitwisePerson.person_id, SplitwisePerson.sw_user_id).where(
        SplitwisePerson.owner_id == user.id))).all())
    saved_names = dict((await db.execute(select(SplitwisePerson.sw_user_id, SplitwisePerson.sw_name).where(
        SplitwisePerson.owner_id == user.id))).all())
    accounts = {p.person.linked_profile_id for p in bill.participants if p.person.linked_profile_id}
    their_sw: dict[UUID, int] = {}
    if accounts:
        their_sw = dict((await db.execute(select(SplitwiseConnection.profile_id, SplitwiseConnection.sw_user_id)
                                          .where(SplitwiseConnection.profile_id.in_(accounts)))).all())
    emails = dict((await db.execute(select(Profile.id, Profile.email).where(Profile.id.in_(accounts)))).all()) \
        if accounts else {}

    split = split_out(bill)
    parts = {p.person_id: p for p in bill.participants}
    people: list[SplitwisePersonPlan] = []
    for sp in split.people:
        person = parts[sp.person_id].person
        match: SwUser | None = None
        how = None
        if person.is_self:
            match, how = me, "you"
        elif sp.person_id in saved:
            sid = saved[sp.person_id]
            match, how = known.get(sid) or SwUser(id=sid, first_name=saved_names.get(sid, person.name)), "saved"
        elif person.linked_profile_id and person.linked_profile_id in their_sw:
            sid = their_sw[person.linked_profile_id]
            match, how = (known.get(sid) or SwUser(id=sid, first_name=person.name)), "account"
        elif person.linked_profile_id and emails.get(person.linked_profile_id):
            email = (emails[person.linked_profile_id] or "").lower()
            found = next((u for u in known.values() if (u.email or "").lower() == email), None)
            if found:
                match, how = found, "account"
        if match is None:
            found = _by_name(known, person.name)
            if found:
                match, how = found, "name"
        people.append(SplitwisePersonPlan(
            person_id=sp.person_id, name=person.name, color_seed=person.color_seed, is_self=person.is_self,
            is_payer=sp.is_payer, owed_cents=sp.total_cents, match=_user_out(match) if match else None, how=how,
            settled=parts[sp.person_id].settled_at is not None))

    matched = {p.match.id for p in people if p.match and not p.is_self}  # you are in every group
    suggested = await _remembered_group(db, user.id, bill) or next(
        (g.id for g in sorted(groups, key=lambda g: g.updated_at or "", reverse=True)
         if matched and matched <= {m.id for m in g.members}), 0)
    if suggested and suggested not in {g.id for g in groups}:
        suggested = 0
    problem = await _not_ready(db, bill)
    return SplitwisePlanOut(
        status=state, ready=problem is None, problem=problem, cost_cents=bill.grand_total_cents or 0,
        currency=bill.currency, me=_user_out(me), friends=[_user_out(u) for u in sorted(friends, key=lambda u: u.name)],
        groups=[SwGroupOut(id=g.id, name=g.name, members=[_user_out(m) for m in g.members]) for g in groups],
        suggested_group_id=bill.splitwise_group_id or suggested, people=people)


async def _even_groups_like(db: AsyncSession, owner_id: UUID, bill: Bill) -> list[Group]:
    """The owner's even groups holding exactly the bill's other people."""
    others = {p.person_id for p in bill.participants if not p.person.is_self}
    if not others:
        return []
    rows = (await db.execute(select(Group, GroupMember.person_id).join(GroupMember, GroupMember.group_id == Group.id)
                             .where(Group.owner_id == owner_id))).all()
    members: dict[UUID, tuple[Group, set[UUID]]] = {}
    for g, pid in rows:
        members.setdefault(g.id, (g, set()))[1].add(pid)
    return [g for g, ids in members.values() if ids == others]


async def _remembered_group(db: AsyncSession, owner_id: UUID, bill: Bill) -> int:
    return next((g.splitwise_group_id for g in await _even_groups_like(db, owner_id, bill) if g.splitwise_group_id), 0)


# ---------------------------------------------------------------------------- send / unlink
async def send(db: AsyncSession, settings: Settings, client: SplitwiseClient | None, user: CurrentUser,
               bill_id: UUID, data: SplitwiseSendIn) -> BillOut:
    sw = _client(client)
    conn, token = await _session(db, settings, user)
    bill = await bills_svc.load_bill(db, user, bill_id, for_update=True, owner_only=True)
    problem = await _not_ready(db, bill)
    if problem:
        raise Conflict("splitwise_not_ready", problem)
    split = split_out(bill)
    picks = {p.person_id: p for p in data.people}
    names = {p.person_id: p.person.name for p in bill.participants}
    selves = {p.person_id for p in bill.participants if p.person.is_self}

    # who each row is on Splitwise (you are always you)
    who: dict[UUID, Who] = {}
    missing: list[str] = []
    for sp in split.people:
        if sp.person_id in selves:
            who[sp.person_id] = Who(user_id=conn.sw_user_id)
            continue
        pick = picks.get(sp.person_id)
        if pick and pick.sw_user_id is not None:
            if pick.sw_user_id == conn.sw_user_id:
                raise BadRequest("splitwise_self", f"{names[sp.person_id]} can't be you on Splitwise.")
            who[sp.person_id] = Who(user_id=pick.sw_user_id)
        elif pick and pick.invite is not None:
            first, *rest = (pick.invite.first_name or names[sp.person_id]).split(" ", 1)
            who[sp.person_id] = Who(email=pick.invite.email.lower(), first_name=first,
                                    last_name=pick.invite.last_name or (rest[0] if rest else None))
        elif sp.total_cents or sp.is_payer:
            missing.append(names[sp.person_id])
    if missing:
        raise Conflict("splitwise_unmatched", f"Choose who {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} "
                       "on Splitwise.", names=missing)

    group_id = data.group_id
    if group_id:
        _, groups = await _lookup(db, sw, conn, token, fresh=True)
        group = next((g for g in groups if g.id == group_id), None)
        if group is None:
            raise Conflict("splitwise_no_group", "That Splitwise group isn't yours any more. Choose another.")
        members = {m.id for m in group.members}
        outside = [pid for pid, w in who.items() if w.user_id is None or w.user_id not in members]
        if outside and not data.add_to_group:
            raise Conflict("splitwise_not_in_group",
                           f"{', '.join(names[p] for p in outside)} {'isn’t' if len(outside) == 1 else 'aren’t'} "
                           f"in {group.name} on Splitwise.", names=[names[p] for p in outside])
        for pid in outside:
            w = who[pid]
            body = {"user_id": w.user_id} if w.user_id is not None else \
                {"first_name": w.first_name, "last_name": w.last_name or "", "email": w.email}
            added = await _guard(db, conn, sw.add_user_to_group(token, group_id, body))
            who[pid] = Who(user_id=added.id)
        _directory.pop(user.id, None)

    shares = [Share(who=who[sp.person_id], paid_cents=bill.grand_total_cents if sp.is_payer else 0,
                    owed_cents=sp.total_cents)
              for sp in split.people if sp.person_id in who]
    exp = exponent(bill.currency)
    note_bits = []
    if bill.settle_currency and bill.fx_rate:
        note_bits.append(f"Rate used in even: 1 {bill.currency} = {bill.fx_rate.normalize():f} {bill.settle_currency}")
    lines = [PersonLines(name="You" if sp.person_id in selves else names[sp.person_id], total_cents=sp.total_cents,
                         items=[(i.name, i.share_cents) for i in sp.items], adjustment_cents=sp.adjustment_cents)
             for sp in split.people]
    try:
        form = expense_form(cost_cents=bill.grand_total_cents or 0, exponent=exp, currency=bill.currency,
                            description=bill.title or bill.merchant or "Bill", when=bill.bill_date,
                            group_id=group_id, shares=shares,
                            notes=details(lines, exp, note=" · ".join(note_bits) or None))
    except PayloadError as exc:
        raise Conflict(exc.code, str(exc)) from None

    bill_version = bill.version
    if bill.splitwise_expense_id is not None and not data.as_new:
        await _guard(db, conn, sw.update_expense(token, bill.splitwise_expense_id, form))
        expense_id = bill.splitwise_expense_id
    else:
        made = await _guard(db, conn, sw.create_expense(token, form))
        expense_id = made.id
        _name_invited(who, made.users)

    # The Splitwise call may have ended the transaction (a refused token commits); load again to write.
    bill = await bills_svc.load_bill(db, user, bill_id, for_update=True, owner_only=True)
    bill.splitwise_expense_id, bill.splitwise_group_id = expense_id, group_id or None
    bill.splitwise_version, bill.splitwise_sent_at, bill.splitwise_sent_by = bill_version, _now(), user.id
    for pid, w in who.items():
        if pid in selves or w.user_id is None:
            continue
        row = await db.get(SplitwisePerson, pid)
        sw_name = names[pid]
        if row is None:
            db.add(SplitwisePerson(person_id=pid, owner_id=user.id, sw_user_id=w.user_id, sw_name=sw_name))
        else:
            row.sw_user_id, row.sw_name = w.user_id, sw_name
    if group_id:
        for g in await _even_groups_like(db, user.id, bill):
            g.splitwise_group_id = group_id
    await db.commit()
    # Anyone already paid in even is paid in Splitwise too. The bill is there either way.
    try:
        await _push_payments(db, settings, sw, user, bill_id, resend=True)
    except AppError as exc:
        logger.warning("splitwise payments not recorded after sending: %s", exc.code)
    db.expunge_all()
    return await bills_svc.get_bill(db, user, bill_id)


def _name_invited(who: dict[UUID, Who], users: tuple[SwUser, ...]) -> None:
    """Someone invited by email has a Splitwise id once the expense exists: remember it (payments need it)."""
    known = {w.user_id for w in who.values() if w.user_id is not None}
    new = [u for u in users if u.id not in known]
    invited = [pid for pid, w in who.items() if w.user_id is None]
    for pid in invited:
        hits = new if len(invited) == len(new) == 1 else [
            u for u in new if _norm(u.first_name) == _norm(who[pid].first_name or "")]
        if len(hits) == 1:
            who[pid] = Who(user_id=hits[0].id)


# ---------------------------------------------------------------------------- payments (even → Splitwise)
async def _push_payments(db: AsyncSession, settings: Settings, client: SplitwiseClient | None, user: CurrentUser,
                         bill_id: UUID, *, resend: bool = False) -> None:
    """Make Splitwise's payments for this bill match its "Paid" marks. ``resend`` also refreshes the
    ones already there (the bill may have changed group, payer or people). Uses the sender's connection."""
    sw = _client(client)
    bill = await bills_svc.load_bill(db, user, bill_id, for_update=True)  # locked: two taps can't pay twice
    unsent = set(bills_svc.splitwise_unsent(bill))
    todo = [p for p in bill.participants
            if p.person_id in unsent or (resend and p.splitwise_payment_id is not None)]
    if bill.splitwise_expense_id is None or not todo:
        return
    conn = await db.get(SplitwiseConnection, bill.splitwise_sent_by or bill.owner_id)
    token = _open(settings, conn.token_enc) if conn else None
    if conn is None or token is None or conn.needs_reconnect_at is not None:
        raise Conflict("splitwise_reconnect", "Splitwise needs connecting again before payments can go there.")
    ids = dict((await db.execute(select(SplitwisePerson.person_id, SplitwisePerson.sw_user_id).where(
        SplitwisePerson.person_id.in_([p.person_id for p in bill.participants])))).all())
    ids |= {p.person_id: conn.sw_user_id for p in bill.participants if p.person.is_self}
    to_id = ids.get(effective_payer(bill))
    due = bills_svc.splitwise_due(bill)
    unmatched: list[str] = []
    failure: SplitwiseError | None = None
    for part in todo:
        cents, from_id = due[part.person_id], ids.get(part.person_id)
        if cents and (from_id is None or to_id is None):
            unmatched.append(part.person.name)
            continue
        try:
            if cents == 0 or from_id == to_id:
                if part.splitwise_payment_id is not None:
                    await _drop(sw, token, part.splitwise_payment_id)
                part.splitwise_payment_id = None
            else:
                form = payment_form(cents=cents, exponent=exponent(bill.currency), currency=bill.currency,
                                    group_id=bill.splitwise_group_id or 0, from_id=from_id, to_id=to_id,
                                    when=part.settled_at, bill=bill.title or bill.merchant or "a bill")
                part.splitwise_payment_id = await _put_payment(sw, token, part.splitwise_payment_id, form)
            part.splitwise_paid_cents = cents or None
        except SplitwiseError as exc:
            failure = exc
            break
    await db.commit()  # keep what Splitwise did take, before reporting what it didn't
    if failure is not None:
        async def again() -> None:
            raise failure
        await _guard(db, conn, again())
    if unmatched:
        raise Conflict("splitwise_unmatched", f"Choose who {', '.join(unmatched)} {'is' if len(unmatched) == 1 else 'are'} "
                       "on Splitwise first: use Update Splitwise.", names=unmatched)


async def _put_payment(sw: SplitwiseClient, token: str, payment_id: int | None, form: dict) -> int:
    if payment_id is not None:
        try:
            await sw.update_expense(token, payment_id, form)
            return payment_id
        except SplitwiseRejected:  # deleted there: record it again
            pass
    made = await sw.create_expense(token, form)
    if not made.payment:  # saved as an ordinary expense: that would be a new debt, so take it back
        await _drop(sw, token, made.id)
        raise SplitwiseRejected("it can't record payments right now")
    return made.id


async def _drop(sw: SplitwiseClient, token: str, expense_id: int) -> None:
    try:
        await sw.delete_expense(token, expense_id)
    except SplitwiseRejected:  # already gone there
        pass


async def after_settlement(db: AsyncSession, settings: Settings, client: SplitwiseClient | None, user: CurrentUser,
                           out: BillOut) -> BillOut:
    """After Paid (or its undo) is saved in even: tell Splitwise. A failure never undoes even's side."""
    if out.splitwise is None or not out.splitwise.payments_pending:
        return out
    try:
        await _push_payments(db, settings, client, user, out.id)
    except AppError as exc:
        logger.warning("splitwise payment still to record: %s", exc.code)
    db.expunge_all()
    return await bills_svc.get_bill(db, user, out.id)


async def send_payments(db: AsyncSession, settings: Settings, client: SplitwiseClient | None, user: CurrentUser,
                        bill_id: UUID) -> BillOut:
    await bills_svc.load_bill(db, user, bill_id, owner_only=True)
    await _push_payments(db, settings, client, user, bill_id)
    db.expunge_all()
    return await bills_svc.get_bill(db, user, bill_id)


async def unlink(db: AsyncSession, settings: Settings, client: SplitwiseClient | None, user: CurrentUser,
                 bill_id: UUID, *, remote: bool) -> BillOut:
    """Track the bill in even again. ``remote`` also deletes the Splitwise copy (skipped when it's gone)."""
    bill = await bills_svc.load_bill(db, user, bill_id, for_update=True, owner_only=True)
    if bill.splitwise_expense_id is None:
        return await bills_svc.get_bill(db, user, bill_id)
    if remote:
        sw = _client(client)
        conn, token = await _session(db, settings, user)
        for payment_id in [p.splitwise_payment_id for p in bill.participants if p.splitwise_payment_id is not None]:
            await _guard(db, conn, _drop(sw, token, payment_id))  # its payments go with it, or they'd be credit
        try:
            await _guard(db, conn, sw.delete_expense(token, bill.splitwise_expense_id))
        except Conflict as exc:
            if exc.code != "splitwise_rejected":  # already gone there is fine; anything else isn't
                raise
        bill = await bills_svc.load_bill(db, user, bill_id, for_update=True, owner_only=True)
    bill.splitwise_expense_id = bill.splitwise_group_id = bill.splitwise_version = None
    bill.splitwise_sent_at = bill.splitwise_sent_by = None
    for p in bill.participants:
        p.splitwise_payment_id = p.splitwise_paid_cents = None
    await db.commit()
    return await bills_svc.get_bill(db, user, bill_id)
