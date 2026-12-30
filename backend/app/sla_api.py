"""Read-only API routes for the SLA Priority Engine:
- GET /staff/priority-queue: breached-first prioritised staff queue with factor breakdowns,
  read-only assignment bounce count, and copyable escalation notice text (not sent).
- GET /staff/supervisor/sla-departments: department-level breached/approaching/within-target
  counts using the exact same SLA logic (supervisor or admin only).
- GET /complaints/{public_id}/sla: public citizen-safe SLA transparency summary and ward-promise
  link (strict allowlist; zero PII, scores, internal diagnostics, staff IDs, or exact GPS).
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from . import sla_priority as sp
from . import ward_works as ww
from .auth import current_staff
from .complaints import NOT_FOUND, PUBLIC_ID_PATTERN
from .errors import ApiProblem
from .models import CATEGORIES
from .ratelimit import enforce
from .store import STAFF_LIST_MAX

public_router = APIRouter(prefix="/complaints", tags=["sla transparency"])
staff_router = APIRouter(prefix="/staff", tags=["sla priority"])


def _limit_track(request: Request) -> None:
    enforce(request, "track_per_ip", "ip")


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _evaluate_entry(entry: dict, now: datetime) -> dict:
    c = entry["complaint"]
    assessment = sp.compute_sla_priority(
        c,
        now=now,
        recurrence_count=entry["recurrenceCount"],
        dispute_count=entry["disputeCount"],
        closure_timestamp=entry["closureTimestamp"],
        assignment_bounce_count=entry["assignmentBounceCount"],
    )
    return {
        "id": c["id"],
        "title": c["title"],
        "category": c["category"],
        "area": c["area"],
        "status": c["status"],
        "verification": c["verification"],
        "department": c["department"],
        "created": c["created"],
        "updated": c["updated"],
        "wardNumber": c["wardNumber"],
        "wardName": c["wardName"],
        "wardLabel": c["wardLabel"],
        **assessment,
    }


@staff_router.get("/priority-queue")
def priority_queue(
    request: Request,
    response: Response,
    staff: dict = Depends(current_staff),
    category: str | None = Query(None, max_length=60),
    department: str | None = Query(None, max_length=120),
    slaState: str | None = Query(None, pattern="^(within_target|approaching|breached)$"),
    band: str | None = Query(None, pattern="^(Critical|High|Medium|Low)$"),
    limit: int = Query(50, ge=1, le=STAFF_LIST_MAX),
    offset: int = Query(0, ge=0),
) -> dict:
    """Staff priority queue computed on read. Sorted: breached first, higher score, older complaint."""
    if category is not None and category not in CATEGORIES:
        raise ApiProblem(422, "invalid_category", "Choose a valid category.")
    now = datetime.now(timezone.utc)
    entries = request.app.state.store.sla_queue_inputs(staff["pk"])
    evaluated = [_evaluate_entry(e, now) for e in entries]

    filtered = evaluated
    if category:
        filtered = [x for x in filtered if x["category"] == category]
    if department:
        dept_l = department.strip().lower()
        filtered = [x for x in filtered if dept_l in (x["department"] or "").lower()]
    if slaState:
        filtered = [x for x in filtered if x["slaState"] == slaState]
    if band:
        filtered = [x for x in filtered if x["priorityBand"] == band]

    filtered.sort(key=sp.sla_queue_sort_key)
    total = len(filtered)
    page = filtered[offset: offset + limit]
    _no_store(response)
    return {
        "algorithmVersion": sp.ALGORITHM_VERSION,
        "computedAt": now.isoformat().replace("+00:00", "Z"),
        "priorityDisclaimer": sp.PRIORITY_DISCLAIMER,
        "slaDisclaimer": sp.SLA_DISCLAIMER,
        "approachingRatio": sp.APPROACHING_RATIO,
        "targets": sp.SLA_TARGETS,
        "summary": {
            "total": len(evaluated),
            "breached": sum(1 for x in evaluated if x["slaState"] == "breached"),
            "approaching": sum(1 for x in evaluated if x["slaState"] == "approaching"),
            "withinTarget": sum(1 for x in evaluated if x["slaState"] == "within_target"),
            "criticalHigh": sum(1 for x in evaluated if x["priorityBand"] in ("Critical", "High")),
        },
        "items": page,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@staff_router.get("/supervisor/sla-departments")
def supervisor_department_sla(
    request: Request,
    response: Response,
    staff: dict = Depends(current_staff),
) -> dict:
    """Department SLA overview for supervisors/admins, using the exact same SLA computation as the staff queue."""
    now = datetime.now(timezone.utc)
    entries = request.app.state.store.supervisor_sla_inputs(staff["pk"])
    evaluated = [_evaluate_entry(e, now) for e in entries]

    by_dept: dict[str, dict] = {}
    for item in evaluated:
        dept = item["department"] or "Awaiting civic review"
        bucket = by_dept.setdefault(dept, {
            "department": dept,
            "total": 0,
            "breached": 0,
            "approaching": 0,
            "withinTarget": 0,
            "criticalHigh": 0,
        })
        bucket["total"] += 1
        if item["slaState"] == "breached":
            bucket["breached"] += 1
        elif item["slaState"] == "approaching":
            bucket["approaching"] += 1
        else:
            bucket["withinTarget"] += 1
        if item["priorityBand"] in ("Critical", "High"):
            bucket["criticalHigh"] += 1

    departments = sorted(by_dept.values(), key=lambda d: (-d["breached"], -d["criticalHigh"], -d["total"], d["department"]))
    _no_store(response)
    return {
        "algorithmVersion": sp.ALGORITHM_VERSION,
        "computedAt": now.isoformat().replace("+00:00", "Z"),
        "priorityDisclaimer": sp.PRIORITY_DISCLAIMER,
        "slaDisclaimer": sp.SLA_DISCLAIMER,
        "totals": {
            "total": len(evaluated),
            "breached": sum(d["breached"] for d in departments),
            "approaching": sum(d["approaching"] for d in departments),
            "withinTarget": sum(d["withinTarget"] for d in departments),
            "criticalHigh": sum(d["criticalHigh"] for d in departments),
        },
        "departments": departments,
    }


@public_router.get("/{public_id}/sla", dependencies=[Depends(_limit_track)])
def get_public_sla(public_id: str, request: Request, response: Response) -> dict:
    """Citizen-safe public SLA transparency view + optional Hebbal Division ward-promise link."""
    if not PUBLIC_ID_PATTERN.fullmatch(public_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    entry = request.app.state.store.public_sla_input(public_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    c = entry["complaint"]
    assessment = sp.compute_sla_priority(
        c,
        recurrence_count=entry["recurrenceCount"],
        dispute_count=entry["disputeCount"],
        closure_timestamp=entry["closureTimestamp"],
    )
    eaasthi_num = c["wardNumber"]
    tender_num = ww.tender_ward_for_eaasthi(eaasthi_num)
    tender_name = None
    if tender_num is not None:
        try:
            dataset = ww.load_ward_works()
            match = next((w for w in dataset["works"] if w["ward"] == tender_num), None)
            tender_name = match["wardName"] if match else None
        except Exception:
            tender_num = None
    _no_store(response)
    return sp.public_sla_view(
        assessment,
        tender_ward_number=tender_num,
        tender_ward_name=tender_name,
        eaasthi_ward_number=eaasthi_num,
        eaasthi_ward_name=c["wardName"],
    )
