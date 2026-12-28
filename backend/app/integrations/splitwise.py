"""Splitwise API v3.0 (https://dev.splitwise.com, OAuth 2 authorization code flow).

Only what even needs: connect (code → token), who you are, your friends and groups, and one
expense per bill (create / update / delete, by exact shares). Splitwise answers 200 even when
it refused something, so every call checks ``errors`` / ``success`` and raises
``SplitwiseRejected`` with Splitwise's reason. 401 → ``SplitwiseAuthError`` (connect again);
429, 5xx and network trouble → ``SplitwiseUnavailable`` (nothing was changed on our side).

``FakeSplitwise`` is the in-memory stand-in for tests and local review.
"""

from __future__ import annotations

import asyncio
import itertools
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

from app.config import Settings

AUTHORIZE_URL = "https://secure.splitwise.com/oauth/authorize"
TOKEN_URL = "https://secure.splitwise.com/oauth/token"
API_BASE = "https://secure.splitwise.com/api/v3.0"
TIMEOUT = httpx.Timeout(15.0, connect=5.0)


class SplitwiseError(Exception):
    pass


class SplitwiseAuthError(SplitwiseError):
    """The token was refused (revoked, or expired): connect again."""


class SplitwiseUnavailable(SplitwiseError):
    """Rate limited, down, or unreachable. Safe to try again."""


class SplitwiseRejected(SplitwiseError):
    """Splitwise looked at the request and said no (its reason is the message)."""


@dataclass(frozen=True)
class SwUser:
    id: int
    first_name: str
    last_name: str | None = None
    email: str | None = None

    @property
    def name(self) -> str:
        return " ".join(p for p in (self.first_name, self.last_name) if p).strip() or (self.email or str(self.id))


@dataclass(frozen=True)
class SwGroup:
    id: int
    name: str
    members: tuple[SwUser, ...]
    simplify_by_default: bool = False
    updated_at: str | None = None


@dataclass(frozen=True)
class SwToken:
    access_token: str
    refresh_token: str | None = None
    expires_in: int | None = None


@dataclass(frozen=True)
class SwExpense:
    """An expense as Splitwise saved it: its id, and who is on it (people invited by email get ids)."""

    id: int
    users: tuple[SwUser, ...] = ()
    payment: bool = False


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    return f"{AUTHORIZE_URL}?" + urlencode({"response_type": "code", "client_id": client_id,
                                           "redirect_uri": redirect_uri, "state": state})


class SplitwiseClient(Protocol):
    def authorize_url(self, redirect_uri: str, state: str) -> str: ...
    async def exchange_code(self, code: str, redirect_uri: str) -> SwToken: ...
    async def current_user(self, token: str) -> SwUser: ...
    async def friends(self, token: str) -> list[SwUser]: ...
    async def groups(self, token: str) -> list[SwGroup]: ...
    async def add_user_to_group(self, token: str, group_id: int, user: dict[str, Any]) -> SwUser: ...
    async def create_expense(self, token: str, form: dict[str, Any]) -> SwExpense: ...
    async def update_expense(self, token: str, expense_id: int, form: dict[str, Any]) -> None: ...
    async def delete_expense(self, token: str, expense_id: int) -> None: ...


def _user(d: dict[str, Any]) -> SwUser:
    return SwUser(id=int(d["id"]), first_name=d.get("first_name") or "", last_name=d.get("last_name"),
                  email=d.get("email"))


def _reason(errors: Any) -> str:
    """Splitwise's errors: {"base": ["..."], "field": ["..."]} or a list or a string."""
    if isinstance(errors, dict):
        parts = [str(m) for v in errors.values() for m in (v if isinstance(v, list) else [v])]
        return "; ".join(parts) or "Splitwise said no."
    if isinstance(errors, list):
        return "; ".join(str(e) for e in errors) or "Splitwise said no."
    return str(errors or "Splitwise said no.")


def _why(resp: httpx.Response) -> str:
    """Splitwise's own reason for a refusal (OAuth `error`/`error_description`, or API `errors`), for logs.
    Never echoes tokens: only those fields are read."""
    try:
        body = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}"
    if not isinstance(body, dict):
        return f"HTTP {resp.status_code}"
    parts = [str(body[k]) for k in ("error", "error_description") if body.get(k)]
    if body.get("errors"):
        parts.append(_reason(body["errors"]))
    return f"HTTP {resp.status_code} " + ("; ".join(parts) or "(no reason given)")


class HttpSplitwise:
    def __init__(self, client_id: str, client_secret: str, http: httpx.AsyncClient | None = None) -> None:
        self.client_id, self.client_secret = client_id, client_secret
        self.http = http or httpx.AsyncClient(timeout=TIMEOUT)
        self.auth_retry_seconds = 1.0

    def authorize_url(self, redirect_uri: str, state: str) -> str:
        return authorize_url(self.client_id, redirect_uri, state)

    async def _send(self, method: str, url: str, **kw: Any) -> dict[str, Any]:
        try:
            resp = await self.http.request(method, url, **kw)
        except httpx.HTTPError as exc:
            raise SplitwiseUnavailable(str(exc)) from exc
        if resp.status_code == 401:
            raise SplitwiseAuthError(f"Splitwise refused the token: {_why(resp)}")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise SplitwiseUnavailable(f"Splitwise answered {resp.status_code}")
        try:
            body = resp.json()
        except ValueError as exc:
            raise SplitwiseUnavailable("Splitwise sent something unreadable") from exc
        if resp.status_code >= 400:
            raise SplitwiseRejected(_reason(body.get("errors") or body.get("error") if isinstance(body, dict) else body))
        if isinstance(body, dict) and body.get("errors"):
            raise SplitwiseRejected(_reason(body["errors"]))
        return body if isinstance(body, dict) else {}

    async def _api(self, token: str, method: str, path: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        async def call() -> dict[str, Any]:
            return await self._send(method, f"{API_BASE}/{path}", json=json,
                                    headers={"Authorization": f"Bearer {token}"})

        try:
            return await call()
        except SplitwiseAuthError:
            # Saved connections are kept until Splitwise really ends them: a lone 401 (nothing was done)
            # must not make anyone sign in again.
            await asyncio.sleep(self.auth_retry_seconds)
            return await call()

    async def exchange_code(self, code: str, redirect_uri: str) -> SwToken:
        body = await self._send("POST", TOKEN_URL, data={
            "client_id": self.client_id, "client_secret": self.client_secret, "grant_type": "authorization_code",
            "code": code, "redirect_uri": redirect_uri})
        if not body.get("access_token"):
            raise SplitwiseRejected("Splitwise didn't give us access.")
        return SwToken(access_token=body["access_token"], refresh_token=body.get("refresh_token"),
                       expires_in=body.get("expires_in"))

    async def current_user(self, token: str) -> SwUser:
        return _user((await self._api(token, "GET", "get_current_user"))["user"])

    async def friends(self, token: str) -> list[SwUser]:
        return [_user(f) for f in (await self._api(token, "GET", "get_friends")).get("friends", [])]

    async def groups(self, token: str) -> list[SwGroup]:
        out = []
        for g in (await self._api(token, "GET", "get_groups")).get("groups", []):
            if int(g["id"]) == 0:  # "non-group expenses": not a real group
                continue
            out.append(SwGroup(id=int(g["id"]), name=g.get("name") or "Group",
                               members=tuple(_user(m) for m in g.get("members", [])),
                               simplify_by_default=bool(g.get("simplify_by_default")), updated_at=g.get("updated_at")))
        return out

    async def add_user_to_group(self, token: str, group_id: int, user: dict[str, Any]) -> SwUser:
        body = await self._api(token, "POST", "add_user_to_group", {"group_id": group_id, **user})
        if not body.get("success"):
            raise SplitwiseRejected(_reason(body.get("errors")))
        return _user(body["user"])

    async def create_expense(self, token: str, form: dict[str, Any]) -> SwExpense:
        body = await self._api(token, "POST", "create_expense", form)
        expenses = body.get("expenses") or []
        if not expenses:
            raise SplitwiseRejected("Splitwise didn't make the expense.")
        made = expenses[0]
        return SwExpense(id=int(made["id"]), payment=bool(made.get("payment")),
                         users=tuple(_user(u["user"]) for u in made.get("users") or [] if u.get("user")))

    async def update_expense(self, token: str, expense_id: int, form: dict[str, Any]) -> None:
        await self._api(token, "POST", f"update_expense/{expense_id}", form)

    async def delete_expense(self, token: str, expense_id: int) -> None:
        body = await self._api(token, "POST", f"delete_expense/{expense_id}")
        if body.get("success") is False:
            raise SplitwiseRejected(_reason(body.get("errors")))


@dataclass
class FakeSplitwise:
    """In-memory Splitwise: one code per token, users, friends, groups and expenses."""

    users: dict[str, SwUser] = field(default_factory=dict)  # token → who it is
    codes: dict[str, str] = field(default_factory=dict)  # code → token
    friend_lists: dict[int, list[SwUser]] = field(default_factory=dict)
    group_list: dict[int, SwGroup] = field(default_factory=dict)
    expenses: dict[int, dict[str, Any]] = field(default_factory=dict)
    revoked: set[str] = field(default_factory=set)
    fail_next: SplitwiseError | None = None
    calls: list[str] = field(default_factory=list)
    _ids: itertools.count = field(default_factory=lambda: itertools.count(9000))

    def add_account(self, first_name: str, *, last_name: str | None = None, email: str | None = None,
                    code: str | None = None) -> SwUser:
        """A Splitwise user; ``code`` is what its OAuth redirect would carry."""
        user = SwUser(id=next(self._ids), first_name=first_name, last_name=last_name, email=email)
        token = f"tok-{user.id}"
        self.users[token] = user
        self.codes[code or f"code-{user.id}"] = token
        self.friend_lists.setdefault(user.id, [])
        return user

    def befriend(self, a: SwUser, b: SwUser) -> None:
        self.friend_lists.setdefault(a.id, []).append(b)
        self.friend_lists.setdefault(b.id, []).append(a)

    def add_group(self, name: str, members: list[SwUser]) -> SwGroup:
        group = SwGroup(id=next(self._ids), name=name, members=tuple(members))
        self.group_list[group.id] = group
        return group

    def authorize_url(self, redirect_uri: str, state: str) -> str:
        """No real sign-in page: straight back to the callback, as if the first account was picked."""
        code = next(iter(self.codes), "no-account")
        return f"{redirect_uri}?" + urlencode({"code": code, "state": state})

    @classmethod
    def demo(cls) -> FakeSplitwise:
        """Local review (SPLITWISE_BACKEND=fake): you, three friends and a group, in memory."""
        fake = cls()
        me = fake.add_account("George", last_name="Demo", email="george@splitwise.example")
        friends = [fake.add_account(n, last_name=last) for n, last in (("Maya", "Tan"), ("Arjun", "Nair"), ("Ben", None))]
        for f in friends:
            fake.befriend(me, f)
        fake.add_group("Hotpot crew", [me, friends[0], friends[1]])
        return fake

    def _who(self, token: str) -> SwUser:
        if self.fail_next is not None:
            err, self.fail_next = self.fail_next, None
            raise err
        if token in self.revoked or token not in self.users:
            raise SplitwiseAuthError("Splitwise refused the token")
        return self.users[token]

    async def exchange_code(self, code: str, redirect_uri: str) -> SwToken:
        self.calls.append("exchange_code")
        if code not in self.codes:
            raise SplitwiseRejected("invalid_grant")
        return SwToken(access_token=self.codes[code])

    async def current_user(self, token: str) -> SwUser:
        self.calls.append("current_user")
        return self._who(token)

    async def friends(self, token: str) -> list[SwUser]:
        self.calls.append("friends")
        return list(self.friend_lists.get(self._who(token).id, []))

    async def groups(self, token: str) -> list[SwGroup]:
        self.calls.append("groups")
        me = self._who(token)
        return [g for g in self.group_list.values() if any(m.id == me.id for m in g.members)]

    async def add_user_to_group(self, token: str, group_id: int, user: dict[str, Any]) -> SwUser:
        self.calls.append("add_user_to_group")
        self._who(token)
        group = self.group_list.get(group_id)
        if group is None:
            raise SplitwiseRejected("That group doesn't exist")
        if "user_id" in user:
            known = [u for us in self.friend_lists.values() for u in us] + list(self.users.values())
            new = next((u for u in known if u.id == int(user["user_id"])), None)
            if new is None:
                raise SplitwiseRejected("You cannot add unknown users to a group by user_id")
        else:
            new = SwUser(id=next(self._ids), first_name=user["first_name"], last_name=user.get("last_name"),
                         email=user.get("email"))
        self.group_list[group_id] = SwGroup(id=group.id, name=group.name, members=(*group.members, new))
        return new

    def _check(self, me: SwUser, form: dict[str, Any]) -> None:
        group_id = int(form.get("group_id", 0))
        ids = {int(v) for k, v in form.items() if k.endswith("__user_id")}
        if group_id:
            group = self.group_list.get(group_id)
            if group is None:
                raise SplitwiseRejected("That group doesn't exist")
            members = {m.id for m in group.members}
            if not ids <= members:
                raise SplitwiseRejected("That user cannot be a member of this group")
        cost = form["cost"]
        owed = sum(float(v) for k, v in form.items() if k.endswith("__owed_share"))
        paid = sum(float(v) for k, v in form.items() if k.endswith("__paid_share"))
        if round(owed, 2) != round(float(cost), 2) or round(paid, 2) != round(float(cost), 2):
            raise SplitwiseRejected("The shares don't add up to the total cost")

    async def create_expense(self, token: str, form: dict[str, Any]) -> SwExpense:
        self.calls.append("create_expense")
        me = self._who(token)
        self._check(me, form)
        expense_id = next(self._ids)
        self.expenses[expense_id] = dict(form)
        users = tuple(SwUser(id=int(form.get(f"users__{i}__user_id") or next(self._ids)),
                             first_name=form.get(f"users__{i}__first_name", ""))
                      for i in range(sum(k.endswith("__owed_share") for k in form)))
        return SwExpense(id=expense_id, users=users, payment=bool(form.get("payment")))

    async def update_expense(self, token: str, expense_id: int, form: dict[str, Any]) -> None:
        self.calls.append("update_expense")
        me = self._who(token)
        if expense_id not in self.expenses:
            raise SplitwiseRejected("Expense not found")
        self._check(me, form)
        self.expenses[expense_id] = dict(form)

    async def delete_expense(self, token: str, expense_id: int) -> None:
        self.calls.append("delete_expense")
        self._who(token)
        self.expenses.pop(expense_id, None)


def build_splitwise(settings: Settings) -> SplitwiseClient | None:
    if settings.splitwise_backend == "fake":
        return FakeSplitwise.demo()
    if settings.splitwise_client_id and settings.splitwise_client_secret:
        return HttpSplitwise(settings.splitwise_client_id, settings.splitwise_client_secret)
    return None
