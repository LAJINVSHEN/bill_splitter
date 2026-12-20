from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.schemas.common import CleanStr, InputModel, OutputModel


class SplitwiseStatusOut(OutputModel):
    enabled: bool  # false: not configured on this server (the app hides Splitwise)
    connected: bool
    name: str | None = None
    email: str | None = None
    needs_reconnect: bool = False  # Splitwise refused the token: connect again


class SplitwiseAuthorizeIn(InputModel):
    next: Annotated[str, Field(max_length=300)] = "/account"  # where to land after connecting

    @field_validator("next")
    @classmethod
    def _local(cls, v: str) -> str:
        return v if v.startswith("/") and not v.startswith("//") else "/account"


class SplitwiseAuthorizeOut(OutputModel):
    url: str


class SplitwiseConnectIn(InputModel):
    code: Annotated[str, Field(min_length=1, max_length=2000)]
    state: Annotated[str, Field(min_length=1, max_length=200)]


class SplitwiseConnectOut(OutputModel):
    status: SplitwiseStatusOut
    next: str


class SwUserOut(OutputModel):
    id: int
    name: str
    email: str | None = None


class SwGroupOut(OutputModel):
    id: int
    name: str
    members: list[SwUserOut]  # you included


class SplitwisePersonPlan(OutputModel):
    person_id: UUID
    name: str
    color_seed: int
    is_self: bool
    is_payer: bool
    owed_cents: int  # bill currency
    match: SwUserOut | None
    how: Literal["you", "saved", "account", "name"] | None
    settled: bool  # already marked paid in even


class SplitwisePlanOut(OutputModel):
    """Everything the "Add to Splitwise" sheet needs, matched as far as we can."""

    status: SplitwiseStatusOut
    ready: bool
    problem: str | None = None  # why it can't be sent yet, in our words
    cost_cents: int = 0
    currency: str = ""
    me: SwUserOut | None = None
    friends: list[SwUserOut] = Field(default_factory=list)
    groups: list[SwGroupOut] = Field(default_factory=list)
    suggested_group_id: int = 0  # 0 = between friends
    people: list[SplitwisePersonPlan] = Field(default_factory=list)


class SwInvite(InputModel):
    email: Annotated[CleanStr, Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
    first_name: Annotated[CleanStr, Field(min_length=1, max_length=60)]
    last_name: Annotated[CleanStr, Field(max_length=60)] | None = None


class SplitwisePick(InputModel):
    person_id: UUID
    sw_user_id: int | None = None
    invite: SwInvite | None = None  # someone not on Splitwise yet (Splitwise emails them)


class SplitwiseSendIn(InputModel):
    group_id: int = Field(0, ge=0)  # 0 = between friends
    people: list[SplitwisePick] = Field(default_factory=list, max_length=60)
    add_to_group: bool = False  # add anyone missing from the group first
    as_new: bool = False  # make a fresh expense (the old one was deleted in Splitwise)
