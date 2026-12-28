from __future__ import annotations

from typing import Annotated, Literal, get_args
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.errors import BadRequest
from app.middleware.auth import CurrentUserDep
from app.schemas.bills import (
    AssignmentsIn,
    BillCreate,
    BillOut,
    BillPatch,
    BillStatus,
    BillSummaryOut,
    ClaimMineIn,
    ParticipantsIn,
    QuickSplitIn,
    ReceiptIn,
    SettlementIn,
    SplitOut,
)
from app.schemas.common import Page
from app.schemas.social import LiveOut
from app.services import bills as svc
from app.services import claims as claims_svc
from app.services import splitwise as splitwise_svc
from app.services.container import ServicesDep

router = APIRouter(prefix="/bills", tags=["bills"])
DB = Annotated[AsyncSession, Depends(get_db)]
_STATUSES = set(get_args(BillStatus))
# The bill version the client edited from (BillOut.version). A stale save is refused (409
# bill_changed) only when someone else changed the same thing since.
BaseVersion = Annotated[int | None, Header(alias="X-Bill-Version", ge=1)]


@router.get("", response_model=Page[BillSummaryOut])
async def list_bills(
    user: CurrentUserDep,
    db: DB,
    status: Annotated[str | None, Query(description="Comma-separated statuses, e.g. draft,review")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    settled: Annotated[bool | None, Query(description="Complete bills with no outstanding balance (true) or an open balance (false)")] = None,
) -> Page[BillSummaryOut]:
    statuses = [s.strip() for s in status.split(",") if s.strip()] if status else None
    if statuses and not set(statuses) <= _STATUSES:
        raise BadRequest("invalid_status", f"status must be one of {sorted(_STATUSES)}")
    return await svc.list_bills(db, user, statuses, limit, cursor, settled=settled)


@router.post("", response_model=BillOut, status_code=201)
async def create_bill(data: BillCreate, user: CurrentUserDep, db: DB) -> BillOut:
    return await svc.create_bill(db, user, data)


@router.delete("", status_code=204)
async def clear_bills(user: CurrentUserDep, db: DB, services: ServicesDep,
                      confirmation: Annotated[Literal["DELETE ALL BILLS"], Query()],
                      permanent: bool = False) -> Response:
    """Every bill. There is deliberately no "one person's bills" variant: people on bills are
    archived, never deleted along with the bills."""
    await svc.clear_bills(db, user, services, permanent=permanent)
    return Response(status_code=204)


@router.get("/{bill_id}", response_model=BillOut)
async def get_bill(bill_id: UUID, user: CurrentUserDep, db: DB) -> BillOut:
    return await svc.get_bill(db, user, bill_id)


@router.get("/{bill_id}/live", response_model=LiveOut)
async def live(bill_id: UUID, user: CurrentUserDep, db: DB,
               version: Annotated[int | None, Query(ge=1)] = None) -> LiveOut:
    """Poll while a shared bill is open: its version, who has it open, and the whole bill when
    ``version`` is behind."""
    return await svc.live(db, user, bill_id, version)


@router.patch("/{bill_id}", response_model=BillOut)
async def patch_bill(bill_id: UUID, data: BillPatch, user: CurrentUserDep, db: DB) -> BillOut:
    return await svc.patch_bill(db, user, bill_id, data)


@router.delete("/{bill_id}", status_code=204)
async def delete_bill(bill_id: UUID, user: CurrentUserDep, db: DB, services: ServicesDep,
                      permanent: bool = False) -> Response:
    await svc.delete_bill(db, user, bill_id, services, permanent=permanent)
    return Response(status_code=204)


@router.put("/{bill_id}/receipt", response_model=BillOut)
async def put_receipt(bill_id: UUID, data: ReceiptIn, user: CurrentUserDep, db: DB,
                      base_version: BaseVersion = None) -> BillOut:
    """Replace items + charges + totals. Always saves (autosave); ``validation`` says if it reconciles."""
    return await svc.put_receipt(db, user, bill_id, data, base_version)


@router.put("/{bill_id}/participants", response_model=BillOut)
async def put_participants(bill_id: UUID, data: ParticipantsIn, user: CurrentUserDep, db: DB) -> BillOut:
    return await svc.put_participants(db, user, bill_id, data)


@router.put("/{bill_id}/assignments", response_model=BillOut)
async def put_assignments(bill_id: UUID, data: AssignmentsIn, user: CurrentUserDep, db: DB,
                          base_version: BaseVersion = None) -> BillOut:
    """Replace the shares of the listed items only (others are untouched)."""
    return await svc.put_assignments(db, user, bill_id, data, base_version)


@router.put("/{bill_id}/quick", response_model=BillOut)
async def put_quick(bill_id: UUID, data: QuickSplitIn, user: CurrentUserDep, db: DB,
                    base_version: BaseVersion = None) -> BillOut:
    """Quick split (no receipt): total shared equally or by shares."""
    return await svc.put_quick(db, user, bill_id, data, base_version)


@router.get("/{bill_id}/split", response_model=SplitOut)
async def get_split(bill_id: UUID, user: CurrentUserDep, db: DB) -> SplitOut:
    return (await svc.get_bill(db, user, bill_id)).split


@router.post("/{bill_id}/participants/{person_id}/settlement", response_model=BillOut)
async def settle(bill_id: UUID, person_id: UUID, user: CurrentUserDep, db: DB, services: ServicesDep,
                 data: SettlementIn | None = None) -> BillOut:
    """Mark a participant as having paid the payer back (idempotent). Recorded in Splitwise too when
    the bill is there; if Splitwise can't take it now, ``splitwise.payments_pending`` says so."""
    out = await svc.settle(db, user, bill_id, person_id, data.amount_cents if data else None)
    return await splitwise_svc.after_settlement(db, services.settings, services.splitwise, user, out)


@router.delete("/{bill_id}/participants/{person_id}/settlement", response_model=BillOut)
async def unsettle(bill_id: UUID, person_id: UUID, user: CurrentUserDep, db: DB, services: ServicesDep) -> BillOut:
    out = await svc.unsettle(db, user, bill_id, person_id)
    return await splitwise_svc.after_settlement(db, services.settings, services.splitwise, user, out)


@router.post("/{bill_id}/claims/mine", response_model=BillOut)
async def claim_mine(bill_id: UUID, data: ClaimMineIn, user: CurrentUserDep, db: DB) -> BillOut:
    """ "I've paid" on a bill shared with you (your full amount). The owner confirms it."""
    return await claims_svc.claim_mine(db, user, bill_id, data.client_key)


@router.delete("/{bill_id}/claims/mine", response_model=BillOut)
async def withdraw_mine(bill_id: UUID, user: CurrentUserDep, db: DB) -> BillOut:
    return await claims_svc.withdraw_mine(db, user, bill_id)
