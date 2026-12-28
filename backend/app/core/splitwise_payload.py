"""A finished bill → one Splitwise expense "by shares". PURE: no I/O, no framework imports.

even's split is already exact to the minor unit (tax, service and rounding included), so the
expense carries it as-is: the payer's ``paid_share`` is the whole cost and everyone's
``owed_share`` is their total. Splitwise checks that both columns add up to ``cost``; we check
first, so a bad payload never leaves the building. Several even rows for one Splitwise user
(say a placeholder and a friend entry) fold into one share.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

MAX_DETAILS = 1800  # keep the notes readable (Splitwise's own limit isn't published)


class PayloadError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Who:
    """A Splitwise user by id, or someone new by email (Splitwise invites them)."""

    user_id: int | None = None
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None

    @property
    def key(self) -> str:
        return f"id:{self.user_id}" if self.user_id is not None else f"email:{(self.email or '').lower()}"


@dataclass(frozen=True)
class Share:
    who: Who
    paid_cents: int
    owed_cents: int


@dataclass(frozen=True)
class PersonLines:
    name: str
    total_cents: int
    items: Sequence[tuple[str, int]]  # (item name, their share)
    adjustment_cents: int  # their part of tax / service / discounts / rounding


def amount(cents: int, exponent: int) -> str:
    """Minor units → Splitwise's decimal string ("12.30", "1200")."""
    if exponent > 2:
        raise PayloadError("splitwise_currency", "Splitwise only takes amounts with up to 2 decimals.")
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 10 ** exponent)
    return f"{sign}{whole}.{frac:0{exponent}d}" if exponent else f"{sign}{whole}"


def fold(shares: Sequence[Share]) -> list[Share]:
    """One share per Splitwise user, in first-seen order."""
    out: dict[str, Share] = {}
    for s in shares:
        prev = out.get(s.who.key)
        out[s.who.key] = s if prev is None else Share(prev.who, prev.paid_cents + s.paid_cents,
                                                       prev.owed_cents + s.owed_cents)
    return list(out.values())


def details(people: Sequence[PersonLines], exponent: int, *, note: str | None = None) -> str:
    """What each person had, so Splitwise shows why: "Maya 31.10: Laksa 12.80, Rice 1.50, tax & service 2.10"."""
    lines = []
    for p in people:
        if p.total_cents == 0:
            continue
        bits = [f"{name} {amount(c, exponent)}" for name, c in p.items if c]
        if p.adjustment_cents:
            bits.append(f"tax & service {amount(p.adjustment_cents, exponent)}")
        lines.append(f"{p.name} {amount(p.total_cents, exponent)}: " + ", ".join(bits) if bits
                     else f"{p.name} {amount(p.total_cents, exponent)}")
    if note:
        lines.append(note)
    text = "\n".join(lines)
    return text if len(text) <= MAX_DETAILS else text[: MAX_DETAILS - 1].rstrip() + "…"


def payment_cents(settled_cents: int, effective_total_cents: int, total_cents: int) -> int:
    """What someone paid, in the bill's own currency (settlements are kept in the converted one)."""
    if settled_cents <= 0 or effective_total_cents <= 0:
        return 0
    return (settled_cents * total_cents * 2 + effective_total_cents) // (2 * effective_total_cents)


def payment_form(*, cents: int, exponent: int, currency: str, group_id: int, from_id: int, to_id: int,
                 when: datetime | None, bill: str) -> dict[str, Any]:
    """A settle-up, as Splitwise stores its own: the debtor paid all of it and the creditor "owes" it."""
    cost, zero = amount(cents, exponent), amount(0, exponent)
    form: dict[str, Any] = {
        "cost": cost, "description": "Payment", "payment": True, "currency_code": currency, "group_id": group_id,
        "details": f"For {bill}"[:200],
        "users__0__user_id": from_id, "users__0__paid_share": cost, "users__0__owed_share": zero,
        "users__1__user_id": to_id, "users__1__paid_share": zero, "users__1__owed_share": cost,
    }
    if when is not None:
        form["date"] = when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return form


def expense_form(*, cost_cents: int, exponent: int, currency: str, description: str, when: date | None,
                 group_id: int, shares: Sequence[Share], notes: str | None) -> dict[str, Any]:
    """The create/update_expense body (flattened ``users__{i}__{field}``)."""
    if cost_cents <= 0:
        raise PayloadError("splitwise_empty", "There's nothing to split yet.")
    folded = [s for s in fold(shares) if s.paid_cents or s.owed_cents]
    if sum(s.paid_cents for s in folded) != cost_cents or sum(s.owed_cents for s in folded) != cost_cents:
        raise PayloadError("splitwise_mismatch", "The shares don't add up to the total, so it wasn't sent.")
    if any(s.paid_cents < 0 or s.owed_cents < 0 for s in folded):
        raise PayloadError("splitwise_negative", "Splitwise can't take a negative share.")
    form: dict[str, Any] = {
        "cost": amount(cost_cents, exponent),
        "description": (description or "Bill")[:100],
        "currency_code": currency,
        "group_id": group_id,
    }
    if when is not None:
        form["date"] = f"{when.isoformat()}T12:00:00Z"
    if notes:
        form["details"] = notes
    for i, s in enumerate(folded):
        p = f"users__{i}__"
        if s.who.user_id is not None:
            form[p + "user_id"] = s.who.user_id
        else:
            if not s.who.email or not s.who.first_name:
                raise PayloadError("splitwise_unmatched", "Someone isn't matched to a Splitwise account.")
            form[p + "email"] = s.who.email
            form[p + "first_name"] = s.who.first_name
            form[p + "last_name"] = s.who.last_name or ""
        form[p + "paid_share"] = amount(s.paid_cents, exponent)
        form[p + "owed_share"] = amount(s.owed_cents, exponent)
    return form
