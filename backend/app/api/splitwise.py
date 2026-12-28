"""Splitwise: connect once (OAuth 2), then add finished bills to it."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import CurrentUserDep
from app.schemas.bills import BillOut
from app.schemas.splitwise import (
    SplitwiseAuthorizeIn,
    SplitwiseAuthorizeOut,
    SplitwiseConnectIn,
    SplitwiseConnectOut,
    SplitwisePlanOut,
    SplitwiseSendIn,
    SplitwiseStatusOut,
)
from app.services import splitwise as svc
from app.services.container import ServicesDep

router = APIRouter(tags=["splitwise"])
DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("/me/splitwise", response_model=SplitwiseStatusOut)
async def status(user: CurrentUserDep, db: DB, services: ServicesDep) -> SplitwiseStatusOut:
    return await svc.status(db, services.settings, services.splitwise, user)


@router.post("/me/splitwise/authorize", response_model=SplitwiseAuthorizeOut)
async def authorize(data: SplitwiseAuthorizeIn, user: CurrentUserDep, db: DB, services: ServicesDep) -> SplitwiseAuthorizeOut:
    """Splitwise's sign-in page for this account (the browser goes there, picks an account, comes back)."""
    return SplitwiseAuthorizeOut(url=await svc.authorize(db, services.settings, services.splitwise, user, data.next))


@router.post("/me/splitwise/connect", response_model=SplitwiseConnectOut)
async def connect(data: SplitwiseConnectIn, user: CurrentUserDep, db: DB, services: ServicesDep) -> SplitwiseConnectOut:
    """The code and state Splitwise sent back to /connect/splitwise."""
    return await svc.connect(db, services.settings, services.splitwise, user, data.code, data.state)


@router.delete("/me/splitwise", status_code=204)
async def disconnect(user: CurrentUserDep, db: DB) -> Response:
    await svc.disconnect(db, user)
    return Response(status_code=204)


@router.get("/bills/{bill_id}/splitwise", response_model=SplitwisePlanOut)
async def plan(bill_id: UUID, user: CurrentUserDep, db: DB, services: ServicesDep) -> SplitwisePlanOut:
    """Groups, friends and who's who, matched as far as we can (owner only)."""
    return await svc.plan(db, services.settings, services.splitwise, user, bill_id)


@router.post("/bills/{bill_id}/splitwise", response_model=BillOut)
async def send(bill_id: UUID, data: SplitwiseSendIn, user: CurrentUserDep, db: DB, services: ServicesDep) -> BillOut:
    """Add the bill to Splitwise, or update the copy already there."""
    return await svc.send(db, services.settings, services.splitwise, user, bill_id, data)


@router.post("/bills/{bill_id}/splitwise/payments", response_model=BillOut)
async def send_payments(bill_id: UUID, user: CurrentUserDep, db: DB, services: ServicesDep) -> BillOut:
    """Record the "Paid" marks Splitwise doesn't have yet (after it was down, or from before this existed)."""
    return await svc.send_payments(db, services.settings, services.splitwise, user, bill_id)


@router.delete("/bills/{bill_id}/splitwise", response_model=BillOut)
async def unlink(bill_id: UUID, user: CurrentUserDep, db: DB, services: ServicesDep,
                 remote: Annotated[bool, Query()] = False) -> BillOut:
    """Track the bill in even again; ``remote=true`` also deletes it in Splitwise."""
    return await svc.unlink(db, services.settings, services.splitwise, user, bill_id, remote=remote)
