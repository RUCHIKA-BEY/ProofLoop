"""SLA Priority Engine: deterministic, explainable, compute-on-read prioritisation and SLA monitoring.
Pure module with no SQL, HTTP, notifications, or lifecycle mutations.

Guardrails:
- Prototype weights and SLA targets are illustrative operational rules, never official BBMP ratings
  or deadlines.
- SLA state is a computed flag only. It never changes complaint status, verification, evidence rules,
  disputes, hash chains, or supervisor decisions.
- The SLA clock ALWAYS starts at the original complaint created_at (UTC) and never restarts on
  assignment, transfer, reopen, or a new resolution round.
- For closed/verified statuses (Marked Resolved, Verified Resolved, Provisionally Closed-Unverified),
  the SLA clock stops at the closure timestamp and freezes. Open complaints (including Disputed and
  Reopened) continue accruing age until closed.
- Escalation notices are generated text only — nothing is ever sent.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

PRIORITY_DISCLAIMER = "Prototype priority score — illustrative operational prioritisation, not an official BBMP rating."
SLA_DISCLAIMER = "Illustrative prototype targets — not official BBMP deadlines."
ESCALATION_NOTICE_LABEL = "Generated escalation notice — not sent."
PUBLIC_SLA_NOTE = (
    "A breached SLA means the illustrative response target has elapsed. "
    "It does not mean the complaint was rejected or closed."
)

ALGORITHM_VERSION = "sla-priority-v1"

# Illustrative prototype weights (sum to exactly 100%).
FACTOR_WEIGHTS: dict[str, Decimal] = {
    "category_severity": Decimal("30"),
    "public_safety_risk": Decimal("20"),
    "complaint_age": Decimal("25"),
    "recurrence": Decimal("10"),
    "dispute_history": Decimal("15"),
}

# Category severity mapping covering all 9 actual categories in models.CATEGORIES.
CATEGORY_SEVERITY_SCORES: dict[str, int] = {
    "Drainage or waterlogging": 85,
    "Potholes": 80,
    "Water leakage": 70,
    "Illegal dumping": 65,
    "Road cracks and damage": 60,
    "Garbage accumulation": 55,
    "Broken streetlights": 55,
    "Damaged footpaths": 50,
    "Other civic issues": 30,
}

# Category-derived physical-hazard baseline used only when staff have not assigned an explicit priority.
CATEGORY_SAFETY_BASELINE: dict[str, int] = {
    "Drainage or waterlogging": 85,
    "Potholes": 80,
    "Broken streetlights": 75,
    "Water leakage": 65,
    "Road cracks and damage": 60,
    "Damaged footpaths": 55,
    "Illegal dumping": 50,
    "Garbage accumulation": 45,
    "Other civic issues": 30,
}

STAFF_PRIORITY_SAFETY_SCORES: dict[str, int] = {
    "urgent": 100,
    "high": 80,
    "normal": 50,
    "low": 20,
}

# Illustrative prototype SLA targets (explicitly includes Critical = 4 hours override).
SLA_TARGETS: dict[str, dict[str, Any]] = {
    "Critical": {
        "targetHours": 4.0,
        "targetLabel": "4 hours (prototype target for Critical)",
        "bandDescription": "Critical — 4-hour prototype response target",
    },
    "High": {
        "targetHours": 48.0,
        "targetLabel": "24–48 hours (48 h breach threshold)",
        "bandDescription": "High — 24–48 hour illustrative target",
    },
    "Medium": {
        "targetHours": 72.0,
        "targetLabel": "48–72 hours (72 h breach threshold)",
        "bandDescription": "Medium — 48–72 hour illustrative target",
    },
    "Low": {
        "targetHours": 168.0,
        "targetLabel": "5–7 days (168 h breach threshold)",
        "bandDescription": "Low — 5–7 day illustrative target",
    },
}

APPROACHING_RATIO = 0.80  # >= 80% of target elapsed => approaching
AGE_SATURATION_HOURS = 168.0  # 7 days -> age factor reaches 100

# Statuses where the SLA clock stops and freezes at the closure timestamp.
CLOSED_SLA_STATUSES: tuple[str, ...] = (
    "Marked Resolved",
    "Verified Resolved",
    "Provisionally Closed-Unverified",
)


def parse_utc(ts: str | datetime | None) -> datetime | None:
    """Parse an ISO 8601 timestamp or datetime into a timezone-aware UTC datetime."""
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)
    text = str(ts).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _round2(value: Decimal | float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _renormalise(raw_factors: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], float]:
    """Renormalise available factor weights so effective weights sum to exactly 100.00%."""
    available = [f for f in raw_factors if f["available"]]
    total_raw = sum((FACTOR_WEIGHTS[f["id"]] for f in available), Decimal("0"))
    if total_raw <= 0:
        for f in raw_factors:
            f["originalWeight"] = _round2(FACTOR_WEIGHTS[f["id"]])
            f["effectiveWeight"] = 0.0
            f["weightedContribution"] = 0.0
        return raw_factors, 0.0

    # Assign rounded effective weights; absorb any rounding remainder on the last available factor.
    eff_weights: dict[str, Decimal] = {}
    running = Decimal("0")
    for idx, f in enumerate(available):
        fid = f["id"]
        if idx == len(available) - 1:
            w = (Decimal("100") - running).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            w = ((FACTOR_WEIGHTS[fid] / total_raw) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            running += w
        eff_weights[fid] = w

    total_score = Decimal("0")
    for f in raw_factors:
        fid = f["id"]
        f["originalWeight"] = _round2(FACTOR_WEIGHTS[fid])
        if not f["available"]:
            f["effectiveWeight"] = 0.0
            f["weightedContribution"] = 0.0
            continue
        ew = eff_weights[fid]
        contrib = (Decimal(str(f["score"])) * ew / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        f["effectiveWeight"] = float(ew)
        f["weightedContribution"] = float(contrib)
        total_score += contrib

    clamped = max(Decimal("0"), min(Decimal("100"), total_score))
    return raw_factors, float(clamped.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def priority_band_for(score: float, staff_priority: str | None = None) -> str:
    """Map normalised score (0-100) and optional explicit staff priority to a band."""
    sp = (staff_priority or "").strip().lower()
    if sp == "urgent" or score >= 75.0:
        return "Critical"
    if sp == "high" or score >= 55.0:
        return "High"
    if score >= 35.0:
        return "Medium"
    return "Low"


def format_duration(hours: float) -> str:
    """Compact human-readable elapsed duration string."""
    h = max(0.0, float(hours))
    if h < 1.0:
        mins = int(round(h * 60))
        return f"{mins} minute" if mins == 1 else f"{mins} minutes"
    if h < 48.0:
        rounded = round(h, 1)
        return f"{int(rounded) if rounded.is_integer() else rounded} hours"
    days = int(h // 24)
    rem = round(h - days * 24, 1)
    if rem <= 0:
        return f"{days} day" if days == 1 else f"{days} days"
    rem_str = int(rem) if rem.is_integer() else rem
    return f"{days}d {rem_str}h"


def build_escalation_notice(
    *,
    complaint_id: str,
    ward_label: str,
    department: str,
    priority_band: str,
    target_label: str,
    elapsed_hours: float,
    hours_over_target: float,
) -> str:
    """Generate copyable escalation notice text. Text only — never sent."""
    over_str = f"{round(max(0.0, hours_over_target), 1)} hours"
    return (
        "ESCALATION NOTICE\n"
        f"{ESCALATION_NOTICE_LABEL}\n\n"
        f"Complaint: {complaint_id}\n"
        f"Ward: {ward_label}\n"
        f"Department: {department}\n"
        f"Priority: {priority_band}\n"
        f"SLA target: {target_label}\n"
        f"Current age: {format_duration(elapsed_hours)}\n"
        f"Time beyond target: {over_str}\n\n"
        "This complaint has exceeded its illustrative operational response target and requires "
        "review by the appropriate department.\n"
        f"({SLA_DISCLAIMER})"
    )


def compute_sla_priority(
    complaint: dict[str, Any],
    *,
    now: datetime | str | None = None,
    recurrence_count: int | None = None,
    dispute_count: int | None = None,
    closure_timestamp: str | datetime | None = None,
    assignment_bounce_count: int | None = None,
) -> dict[str, Any]:
    """Deterministically compute priority score, band, SLA clock state and explanation.

    `complaint` must provide:
      - id (public_id)
      - category
      - status
      - created (ISO UTC created_at)
    Optional:
      - updated (fallback closure timestamp only when status is closed and closure_timestamp is absent)
      - department
      - priority (optional staff-assigned: low/normal/high/urgent)
      - wardLabel (display string; honest fallback when unassigned)
    """
    now_dt = parse_utc(now) or datetime.now(timezone.utc)
    created_dt = parse_utc(complaint.get("created"))
    status = str(complaint.get("status") or "")
    category = str(complaint.get("category") or "")
    department = str(complaint.get("department") or "Awaiting civic review")
    staff_priority = complaint.get("priority")
    public_id = str(complaint.get("id") or "")
    ward_label = str(complaint.get("wardLabel") or "Unassigned / unverified ward")

    frozen_at_closure = status in CLOSED_SLA_STATUSES
    closure_dt = None
    closure_source = None
    if frozen_at_closure:
        if closure_timestamp is not None:
            closure_dt = parse_utc(closure_timestamp)
            closure_source = "closure_event_or_claim"
        if closure_dt is None and complaint.get("updated") is not None:
            closure_dt = parse_utc(complaint.get("updated"))
            closure_source = "updated_at_fallback"

    end_dt = closure_dt if (frozen_at_closure and closure_dt is not None) else now_dt
    if created_dt is None:
        elapsed_hours: float | None = None
        age_available = False
    else:
        elapsed_hours = max(0.0, (end_dt - created_dt).total_seconds() / 3600.0)
        age_available = True

    # Factor 1: Category severity
    if category in CATEGORY_SEVERITY_SCORES:
        cat_score: float | None = float(CATEGORY_SEVERITY_SCORES[category])
        cat_factor = {
            "id": "category_severity",
            "name": "Category severity",
            "available": True,
            "score": cat_score,
            "source": "configured_category_map",
            "explanation": f"Category '{category}' has prototype severity score {int(cat_score)}/100.",
        }
    else:
        cat_factor = {
            "id": "category_severity",
            "name": "Category severity",
            "available": False,
            "score": None,
            "source": "unknown_category_excluded",
            "explanation": f"Category '{category or 'unknown'}' has no mapped severity; excluded and weights renormalised.",
        }

    # Factor 2: Public-safety risk (staff priority override or documented category hazard baseline)
    sp = (str(staff_priority).strip().lower() if staff_priority else "")
    if sp in STAFF_PRIORITY_SAFETY_SCORES:
        safety_score = float(STAFF_PRIORITY_SAFETY_SCORES[sp])
        safety_factor = {
            "id": "public_safety_risk",
            "name": "Public-safety risk indicator",
            "available": True,
            "score": safety_score,
            "source": "staff_assigned_priority",
            "explanation": f"Staff-assigned priority '{sp}' maps to safety indicator {int(safety_score)}/100.",
        }
    elif category in CATEGORY_SAFETY_BASELINE:
        safety_score = float(CATEGORY_SAFETY_BASELINE[category])
        safety_factor = {
            "id": "public_safety_risk",
            "name": "Public-safety risk indicator",
            "available": True,
            "score": safety_score,
            "source": "category_hazard_baseline",
            "explanation": (
                f"Illustrative category hazard baseline for '{category}' ({int(safety_score)}/100); "
                "no independent safety inspection data on file."
            ),
        }
    else:
        safety_factor = {
            "id": "public_safety_risk",
            "name": "Public-safety risk indicator",
            "available": False,
            "score": None,
            "source": "not_assessed",
            "explanation": "Public-safety risk could not be mapped for this category; excluded and weights renormalised.",
        }

    # Factor 3: Complaint age (from original created_at; frozen at closure if closed)
    if age_available and elapsed_hours is not None:
        age_score = _round2(min(100.0, (elapsed_hours / AGE_SATURATION_HOURS) * 100.0))
        clock_note = "frozen at closure" if frozen_at_closure else "running from original created_at"
        age_factor = {
            "id": "complaint_age",
            "name": "Complaint age",
            "available": True,
            "score": age_score,
            "source": closure_source or "created_at_utc",
            "explanation": f"Elapsed {format_duration(elapsed_hours)} ({clock_note}; caps at 100 after 7 days).",
        }
    else:
        age_factor = {
            "id": "complaint_age",
            "name": "Complaint age",
            "available": False,
            "score": None,
            "source": "missing_created_at",
            "explanation": "Original created_at timestamp unavailable; age excluded and weights renormalised.",
        }

    # Factor 4: Confirmed recurrence (active merged duplicate links only; never guess by ward)
    if recurrence_count is None:
        rec_factor = {
            "id": "recurrence",
            "name": "Confirmed recurrence",
            "available": False,
            "score": None,
            "source": "recurrence_unavailable",
            "explanation": "Confirmed recurrence history unavailable; excluded rather than assigning an invented risk score.",
        }
    else:
        rc = max(0, int(recurrence_count))
        rec_score = float(min(100, rc * 35))
        rec_factor = {
            "id": "recurrence",
            "name": "Confirmed recurrence",
            "available": True,
            "score": rec_score,
            "source": "confirmed_merges",
            "explanation": (
                f"{rc} confirmed merged duplicate complaint{'s' if rc != 1 else ''} linked to this issue."
                if rc > 0 else "No confirmed duplicate/recurrence links on file."
            ),
        }

    # Factor 5: Dispute / challenge history (read-only)
    if dispute_count is None:
        disp_factor = {
            "id": "dispute_history",
            "name": "Dispute history",
            "available": False,
            "score": None,
            "source": "dispute_history_unavailable",
            "explanation": "Dispute history unavailable; excluded and weights renormalised.",
        }
    else:
        dc = max(0, int(dispute_count))
        if status in ("Disputed", "Reopened"):
            disp_score = 100.0 if dc >= 2 else 90.0
            disp_desc = f"Currently {status} ({dc} recorded challenge{'s' if dc != 1 else ''})."
        elif dc == 0:
            disp_score = 0.0
            disp_desc = "No prior closure challenges recorded."
        elif dc == 1:
            disp_score = 70.0
            disp_desc = "1 prior closure challenge recorded."
        else:
            disp_score = 100.0
            disp_desc = f"{dc} prior closure challenges recorded."
        disp_factor = {
            "id": "dispute_history",
            "name": "Dispute history",
            "available": True,
            "score": disp_score,
            "source": "resolution_events_read_only",
            "explanation": disp_desc,
        }

    factors, score = _renormalise([cat_factor, safety_factor, age_factor, rec_factor, disp_factor])
    band = priority_band_for(score, staff_priority)
    target_cfg = SLA_TARGETS[band]
    target_hours = float(target_cfg["targetHours"])
    target_label = target_cfg["targetLabel"]

    if elapsed_hours is None:
        sla_state = "within_target"
        hours_over_target = 0.0
        breached = False
    elif elapsed_hours > target_hours:
        sla_state = "breached"
        hours_over_target = round(elapsed_hours - target_hours, 2)
        breached = True
    elif elapsed_hours >= target_hours * APPROACHING_RATIO:
        sla_state = "approaching"
        hours_over_target = 0.0
        breached = False
    else:
        sla_state = "within_target"
        hours_over_target = 0.0
        breached = False

    # Compact factor explanation built strictly from actual available factors.
    highlights: list[str] = []
    if safety_factor["available"] and (safety_factor["score"] or 0) >= 65:
        highlights.append("public-safety indicator")
    if rec_factor["available"] and (recurrence_count or 0) > 0:
        highlights.append(f"{recurrence_count} confirmed recurrence")
    if disp_factor["available"] and ((dispute_count or 0) > 0 or status in ("Disputed", "Reopened")):
        highlights.append("dispute history")
    if age_available and elapsed_hours is not None:
        age_tag = f"{format_duration(elapsed_hours)} (closed)" if frozen_at_closure else f"{format_duration(elapsed_hours)} elapsed"
        highlights.append(age_tag)
    if not highlights:
        highlights.append(category or "baseline category")
    explanation = f"{band} priority — " + " + ".join(highlights) + "."

    escalation_notice = (
        build_escalation_notice(
            complaint_id=public_id,
            ward_label=ward_label,
            department=department,
            priority_band=band,
            target_label=target_label,
            elapsed_hours=elapsed_hours or 0.0,
            hours_over_target=hours_over_target,
        )
        if breached else None
    )

    return {
        "algorithmVersion": ALGORITHM_VERSION,
        "id": public_id,
        "priorityScore": score,
        "priorityBand": band,
        "targetHours": target_hours,
        "targetLabel": target_label,
        "approachingRatio": APPROACHING_RATIO,
        "slaState": sla_state,
        "breached": breached,
        "frozenAtClosure": frozen_at_closure,
        "closureTimestamp": closure_dt.isoformat().replace("+00:00", "Z") if (frozen_at_closure and closure_dt) else None,
        "elapsedHours": round(elapsed_hours, 2) if elapsed_hours is not None else None,
        "elapsedLabel": format_duration(elapsed_hours) if elapsed_hours is not None else "Unknown",
        "hoursOverTarget": hours_over_target,
        "explanation": explanation,
        "factors": factors,
        "assignmentBounceCount": int(assignment_bounce_count) if assignment_bounce_count is not None else None,
        "escalationNotice": escalation_notice,
        "escalationNoticeLabel": ESCALATION_NOTICE_LABEL if breached else None,
        "priorityDisclaimer": PRIORITY_DISCLAIMER,
        "slaDisclaimer": SLA_DISCLAIMER,
    }


def sla_queue_sort_key(item: dict[str, Any]) -> tuple:
    """Deterministic sort: breached first, then higher priority score, then older complaint."""
    breached_rank = 0 if item.get("breached") else 1
    score = float(item.get("priorityScore") or 0.0)
    created_dt = parse_utc(item.get("created"))
    created_ts = created_dt.timestamp() if created_dt is not None else float("inf")
    return (breached_rank, -score, created_ts, str(item.get("id") or ""))


def public_sla_view(assessment: dict[str, Any], *, tender_ward_number: int | None = None,
                    tender_ward_name: str | None = None, eaasthi_ward_number: int | None = None,
                    eaasthi_ward_name: str | None = None) -> dict[str, Any]:
    """Citizen-safe allowlist projection for public SLA transparency and ward-promise link.

    Never exposes internal factor diagnostics, scores, bounce counts, staff IDs, GPS, PII,
    escalation notices, or any field containing sensitive operational detail.
    """
    return {
        "complaintId": assessment["id"],
        "priorityBand": assessment["priorityBand"],
        "targetHours": assessment["targetHours"],
        "targetLabel": assessment["targetLabel"],
        "slaState": assessment["slaState"],
        "breached": bool(assessment["breached"]),
        "frozenAtClosure": bool(assessment["frozenAtClosure"]),
        "elapsedLabel": assessment["elapsedLabel"],
        "disclaimer": SLA_DISCLAIMER,
        "note": PUBLIC_SLA_NOTE,
        "wardLink": {
            "available": tender_ward_number is not None,
            "tenderWardNumber": tender_ward_number,
            "tenderWardName": tender_ward_name,
            "eAasthiWardNumber": eaasthi_ward_number,
            "eAasthiWardName": eaasthi_ward_name,
            "reason": None if tender_ward_number is not None else (
                "No verified Hebbal Division tender ward link is available for this complaint."
            ),
        },
    }
