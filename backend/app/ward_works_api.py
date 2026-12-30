"""Read-only public API for the Ward-Works Promise Layer (BBMP Hebbal Division Tender
EE/HBL/TEND/04/2025-26 + live aggregate counts + historical part-8 baseline).

No writes, no DB tables for tender rows, no PII or private complaint fields.
"""

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response

from . import ward_works as ww
from .ratelimit import enforce

router = APIRouter(prefix="/wards", tags=["ward works transparency"])


def _limit_track(request: Request) -> None:
    enforce(request, "track_per_ip", "ip")


def _dataset():
    return ww.load_ward_works()


def _part8():
    return ww.load_historical_part8()


@router.get("/promises", dependencies=[Depends(_limit_track)])
def list_ward_promises(request: Request, response: Response) -> dict:
    """Overview of all 8 Hebbal Division wards (29 sanctioned works) with live aggregate counts."""
    by_ward, missing_ward = request.app.state.store.ward_promise_counts()
    response.headers["Cache-Control"] = "no-store"
    return ww.build_all_ward_promises(_dataset(), by_ward, missing_ward, _part8())


@router.get("/{ward_number}/promises", dependencies=[Depends(_limit_track)])
def get_ward_promise(
    request: Request,
    response: Response,
    ward_number: int = Path(..., ge=1, le=9999),
) -> dict:
    """Public read-only promise view for one Hebbal Division tender ward (61-68)."""
    dataset = _dataset()
    by_ward, _ = request.app.state.store.ward_promise_counts()
    payload = ww.build_ward_promise_detail(ward_number, dataset, by_ward, _part8())
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail=f"No BBMP Hebbal Division tender dataset works exist for ward {ward_number}.",
        )
    response.headers["Cache-Control"] = "no-store"
    return payload
