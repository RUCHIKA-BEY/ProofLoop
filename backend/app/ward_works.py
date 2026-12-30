"""Ward-Works Promise Layer: read-only static loader and aggregator for BBMP Hebbal Division Tender
EE/HBL/TEND/04/2025-26 (29 sanctioned works) and the historical BBMP grievance extract (part 8,
Feb-May 2020). Pure module with no SQL or HTTP.

Data-honesty rules:
- Tender rows are never inserted into the complaints table and never get invented contractors,
  completion dates, or verification scores.
- Costs are always labelled "Estimated sanctioned amount" (in Rs lakh), never actual expenditure.
- Tender ward numbers (61-68) use a different delimitation than the app's e-Aasthi ward seed
  (where e.g. 61 is S.K. Garden and 18 is Radhakrishna Temple Ward). Cross-references are explicit
  by ward identity, never by raw ward-number collision.
- Ward 66 (Chamundinagar) is absent from both the e-Aasthi seed list and the part 8 extract; that
  absence is reported honestly rather than guessed or fabricated.
"""

from __future__ import annotations

import json
import math
from decimal import Decimal
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "seeds"
HEBBAL_WORKS_PATH = DATA_DIR / "hebbal_ward_works.json"
PART8_AGGREGATES_PATH = DATA_DIR / "bbmp_grievances_part8_aggregates.json"

TENDER_REF = "EE/HBL/TEND/04/2025-26"
TENDER_SOURCE_LABEL = "Transcribed from BBMP Hebbal Division Tender EE/HBL/TEND/04/2025-26 — not a live feed"
HISTORICAL_SOURCE_LABEL = "BBMP grievance extract, Feb–May 2020 (part 8) — historical baseline, not live data"
LIVE_DATA_LABEL = "Live ProofLoop complaint counts — includes synthetic demo complaints"
NOT_IN_TENDER = "Not in tender dataset"
NUMBERING_NOTE = (
    "BBMP Hebbal Division Tender EE/HBL/TEND/04/2025-26 uses ward numbers 61–68, whereas the "
    "e-Aasthi ward directory in ProofLoop uses different numbers for those same localities "
    "(for example, Radhakrishna Temple is e-Aasthi ward 18 while e-Aasthi ward 61 is S.K. Garden). "
    "Live complaints are matched explicitly by ward identity, never by colliding ward numbers."
)

# Explicit ward-identity cross-walk: tender ward number -> (e-Aasthi ward_number, e-Aasthi ward_name) or None.
TENDER_TO_EAASTHI_WARD: dict[int, tuple[int, str] | None] = {
    61: (18, "Radhakrishna Temple Ward"),
    62: (19, "Sanjaynagar"),
    63: (21, "Hebbal"),
    64: (22, "Vishwanatha Nagenahalli"),
    65: (33, "Manorayanapalya"),
    66: None,  # Chamundinagar is not present in seeds/wards_e_aasthi.json
    67: (20, "Ganganagar"),
    68: (46, "Jayachamarajendra Nagar"),
}

EAASTHI_TO_TENDER_WARD: dict[int, int] = {
    mapping[0]: tender_ward
    for tender_ward, mapping in TENDER_TO_EAASTHI_WARD.items()
    if mapping is not None
}

# Explicit ward-name cross-walk: tender ward number -> exact key in bbmp_grievances_part8_aggregates.json["by_ward"].
# Note: "Gangenahalli" (29 rows in part 8) is a separate ward name and is intentionally NOT mapped to Ganganagar.
TENDER_TO_PART8_WARD: dict[int, str | None] = {
    61: "Radhakrishna Temple",
    62: "Sanjay Nagar",
    63: "Hebbal",
    64: "Vishwanathnagenahalli",
    65: "Manorayanapalya",
    66: None,  # Absent in citizen-grievances_part_8.csv
    67: "Ganga Nagar",
    68: "Jayachamarajendra Nagar",
}

# Exact status -> public display category mapping (zero double counting; every lifecycle status lands in exactly one bucket).
STATUS_BUCKET_MAP: dict[str, str] = {
    "Submitted": "submitted",
    "Under Review": "inProgress",
    "Assigned": "inProgress",
    "In Progress": "inProgress",
    "Under Construction": "inProgress",
    "Work Completed": "inProgress",
    "Verification In Progress": "inProgress",
    "On Hold": "inProgress",
    "Reopened": "inProgress",
    "Marked Resolved": "markedResolved",
    "Verified Resolved": "verifiedResolved",
    "Provisionally Closed-Unverified": "provisionallyClosedUnverified",
    "Disputed": "disputed",
}

EXPECTED_WORK_COUNT = 29
_NULL_AWARD_FIELDS = ("contractor", "completion_date", "verification_score")


def _fmt_lakh(value: float) -> str:
    d = Decimal(str(value))
    if d == d.to_integral_value():
        return str(int(d))
    return f"{d.normalize()}"


def blank_counts() -> dict[str, int]:
    return {
        "total": 0,
        "submitted": 0,
        "inProgress": 0,
        "markedResolved": 0,
        "verifiedResolved": 0,
        "provisionallyClosedUnverified": 0,
        "disputed": 0,
    }


def add_status_counts(status_map: dict[str, int]) -> dict[str, int]:
    """Fold raw complaint status counts into non-overlapping public display buckets."""
    out = blank_counts()
    for status, count in status_map.items():
        n = int(count)
        if n <= 0:
            continue
        bucket = STATUS_BUCKET_MAP.get(status, "inProgress")
        out[bucket] += n
        out["total"] += n
    return out


def load_ward_works(path: str | Path = HEBBAL_WORKS_PATH, *, expected_count: int | None = EXPECTED_WORK_COUNT) -> dict[str, Any]:
    """Load and validate the static BBMP Hebbal Division tender dataset.

    Raises ValueError on malformed records, duplicate IDs, non-positive/non-finite costs,
    or unexpected record counts. Preserves null contractor/completion_date/verification_score.
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("works"), list):
        raise ValueError("Tender dataset must be a JSON object with a 'works' list.")
    works_raw = raw["works"]
    if expected_count is not None and len(works_raw) != expected_count:
        raise ValueError(f"Expected {expected_count} tender works, found {len(works_raw)}.")

    seen_ids: set[str] = set()
    ward_names: dict[int, str] = {}
    works: list[dict[str, Any]] = []
    for idx, entry in enumerate(works_raw):
        if not isinstance(entry, dict):
            raise ValueError(f"Work at index {idx} must be an object.")
        work_id = str(entry.get("id") or "").strip()
        if not work_id:
            raise ValueError(f"Work at index {idx} is missing 'id'.")
        if work_id in seen_ids:
            raise ValueError(f"Duplicate tender work id: {work_id!r}.")
        seen_ids.add(work_id)

        ward_num = entry.get("ward")
        if isinstance(ward_num, bool) or not isinstance(ward_num, int) or ward_num < 1:
            raise ValueError(f"Work {work_id}: invalid ward number {ward_num!r}.")
        ward_name = str(entry.get("ward_name") or "").strip()
        if not ward_name:
            raise ValueError(f"Work {work_id}: missing ward_name.")
        if ward_names.setdefault(ward_num, ward_name) != ward_name:
            raise ValueError(f"Ward {ward_num} has inconsistent names: {ward_names[ward_num]!r} vs {ward_name!r}.")

        description = str(entry.get("work") or "").strip()
        if not description:
            raise ValueError(f"Work {work_id}: missing work description.")

        cost = entry.get("est_cost_lakh")
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost <= 0:
            raise ValueError(f"Work {work_id}: est_cost_lakh must be a positive finite number.")

        preserved: dict[str, Any] = {}
        for field in _NULL_AWARD_FIELDS:
            if field in entry and entry[field] is not None:
                preserved[field] = entry[field]
            else:
                preserved[field] = None

        works.append({
            "id": work_id,
            "sl": entry.get("sl"),
            "ward": ward_num,
            "wardName": ward_name,
            "work": description,
            "estCostLakh": round(float(cost), 2),
            "contractor": preserved["contractor"],
            "completionDate": preserved["completion_date"],
            "verificationScore": preserved["verification_score"],
            "contractorLabel": preserved["contractor"] if preserved["contractor"] is not None else NOT_IN_TENDER,
            "completionDateLabel": preserved["completion_date"] if preserved["completion_date"] is not None else NOT_IN_TENDER,
            "verificationScoreLabel": (
                str(preserved["verification_score"]) if preserved["verification_score"] is not None else NOT_IN_TENDER
            ),
        })

    return {
        "dataset": raw.get("dataset") or "",
        "source": raw.get("source") or "",
        "notes": raw.get("notes") or "",
        "tenderRef": raw.get("tender_ref") or TENDER_REF,
        "tenderDate": raw.get("tender_date"),
        "bidDue": raw.get("bid_due"),
        "works": works,
    }


def load_historical_part8(path: str | Path = PART8_AGGREGATES_PATH) -> dict[str, Any] | None:
    """Load the static part-8 BBMP grievance aggregates JSON if present."""
    p = Path(path)
    if not p.exists():
        return None
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("by_ward"), dict):
        raise ValueError("Historical aggregates JSON must contain a 'by_ward' object.")
    return raw


def _historical_strip(tender_ward: int, part8: dict[str, Any] | None) -> dict[str, Any]:
    if part8 is None:
        return {
            "available": False,
            "sourceLabel": HISTORICAL_SOURCE_LABEL,
            "dateRange": None,
            "wardNameInExtract": None,
            "total": None,
            "status": {},
            "topCategories": [],
            "note": "Historical grievance aggregates file is not available.",
        }
    key = TENDER_TO_PART8_WARD.get(tender_ward)
    if not key or key not in part8["by_ward"]:
        return {
            "available": False,
            "sourceLabel": HISTORICAL_SOURCE_LABEL,
            "dateRange": part8.get("date_range"),
            "wardNameInExtract": key,
            "total": None,
            "status": {},
            "topCategories": [],
            "note": (
                f"This ward is not present in the Feb–May 2020 part-8 grievance extract "
                f"(which covers {part8.get('rows', 'unknown')} rows across a subset of wards)."
            ),
        }
    entry = part8["by_ward"][key]
    cats = sorted(
        ({"category": k, "count": int(v)} for k, v in (entry.get("category") or {}).items()),
        key=lambda item: (-item["count"], item["category"]),
    )[:5]
    return {
        "available": True,
        "sourceLabel": HISTORICAL_SOURCE_LABEL,
        "dateRange": part8.get("date_range"),
        "wardNameInExtract": key,
        "total": int(entry.get("total") or 0),
        "status": {str(k): int(v) for k, v in (entry.get("status") or {}).items()},
        "topCategories": cats,
        "note": (
            "Aggregates from BBMP citizen-grievances_part_8.csv (Feb–May 2020) only. "
            "Kept strictly separate from live ProofLoop complaints."
        ),
    }


def _works_by_ward(dataset: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    grouped: dict[int, list[dict[str, Any]]] = {}
    for w in dataset["works"]:
        grouped.setdefault(w["ward"], []).append(w)
    for wlist in grouped.values():
        wlist.sort(key=lambda item: (item["sl"] if isinstance(item["sl"], int) else 9999, item["id"]))
    return grouped


def promise_reveal_text(total_est_cost_lakh: float, total_complaints: int, verified_resolved: int) -> str:
    return (
        f"₹{_fmt_lakh(total_est_cost_lakh)} lakh sanctioned for this ward — "
        f"{total_complaints} complaints, {verified_resolved} verified resolved"
    )


def build_all_ward_promises(
    dataset: dict[str, Any],
    live_status_by_eaasthi_ward: dict[int, dict[str, int]],
    missing_ward_status_counts: dict[str, int],
    part8: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the read-only overview of all Hebbal Division tender wards."""
    grouped = _works_by_ward(dataset)
    wards_out: list[dict[str, Any]] = []
    grand_total_lakh = 0.0
    grand_works = 0

    for tender_ward in sorted(grouped):
        works = grouped[tender_ward]
        ward_name = works[0]["wardName"]
        total_lakh = round(sum(w["estCostLakh"] for w in works), 2)
        grand_total_lakh += total_lakh
        grand_works += len(works)

        mapping = TENDER_TO_EAASTHI_WARD.get(tender_ward)
        if mapping is not None:
            eaasthi_num, eaasthi_name = mapping
            counts = add_status_counts(live_status_by_eaasthi_ward.get(eaasthi_num, {}))
            matched_in_directory = True
        else:
            eaasthi_num, eaasthi_name = None, None
            counts = blank_counts()
            matched_in_directory = False

        wards_out.append({
            "wardNumber": tender_ward,
            "wardName": ward_name,
            "eAasthiWardNumber": eaasthi_num,
            "eAasthiWardName": eaasthi_name,
            "matchedInWardDirectory": matched_in_directory,
            "workCount": len(works),
            "totalEstCostLakh": total_lakh,
            "totalEstCostLabel": "Estimated sanctioned amount",
            "liveComplaints": counts,
            "promiseReveal": promise_reveal_text(total_lakh, counts["total"], counts["verifiedResolved"]),
            "hasHistoricalBaseline": _historical_strip(tender_ward, part8)["available"],
        })

    return {
        "tenderRef": dataset["tenderRef"],
        "tenderDate": dataset["tenderDate"],
        "bidDue": dataset["bidDue"],
        "sourceLabel": TENDER_SOURCE_LABEL,
        "sourceUrl": dataset["source"],
        "liveDataLabel": LIVE_DATA_LABEL,
        "historicalSourceLabel": HISTORICAL_SOURCE_LABEL,
        "numberingNote": NUMBERING_NOTE,
        "totalWorks": grand_works,
        "totalEstCostLakh": round(grand_total_lakh, 2),
        "totalEstCostLabel": "Estimated sanctioned amount",
        "wards": wards_out,
        "unassignedWardComplaints": add_status_counts(missing_ward_status_counts),
        "statusMapping": dict(STATUS_BUCKET_MAP),
    }


def build_ward_promise_detail(
    tender_ward: int,
    dataset: dict[str, Any],
    live_status_by_eaasthi_ward: dict[int, dict[str, int]],
    part8: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Assemble the read-only detail payload for a single Hebbal Division tender ward."""
    grouped = _works_by_ward(dataset)
    works = grouped.get(tender_ward)
    if not works:
        return None
    ward_name = works[0]["wardName"]
    total_lakh = round(sum(w["estCostLakh"] for w in works), 2)
    mapping = TENDER_TO_EAASTHI_WARD.get(tender_ward)
    if mapping is not None:
        eaasthi_num, eaasthi_name = mapping
        counts = add_status_counts(live_status_by_eaasthi_ward.get(eaasthi_num, {}))
        matched_in_directory = True
        live_note = LIVE_DATA_LABEL
    else:
        eaasthi_num, eaasthi_name = None, None
        counts = blank_counts()
        matched_in_directory = False
        live_note = (
            f"This ward ({ward_name}) is not present in the e-Aasthi ward directory loaded in ProofLoop; "
            "live complaint counts cannot be matched automatically."
        )

    return {
        "wardNumber": tender_ward,
        "wardName": ward_name,
        "eAasthiWardNumber": eaasthi_num,
        "eAasthiWardName": eaasthi_name,
        "matchedInWardDirectory": matched_in_directory,
        "tenderRef": dataset["tenderRef"],
        "tenderDate": dataset["tenderDate"],
        "bidDue": dataset["bidDue"],
        "sourceLabel": TENDER_SOURCE_LABEL,
        "sourceUrl": dataset["source"],
        "liveDataLabel": live_note,
        "numberingNote": NUMBERING_NOTE,
        "workCount": len(works),
        "totalEstCostLakh": total_lakh,
        "totalEstCostLabel": "Estimated sanctioned amount",
        "works": works,
        "liveComplaints": counts,
        "promiseReveal": promise_reveal_text(total_lakh, counts["total"], counts["verifiedResolved"]),
        "historicalBaseline": _historical_strip(tender_ward, part8),
        "statusMapping": dict(STATUS_BUCKET_MAP),
    }


def tender_ward_for_eaasthi(eaasthi_ward_number: int | None) -> int | None:
    """Resolve an e-Aasthi ward number (from complaints.ward_pk) to a Hebbal Division tender ward number."""
    if eaasthi_ward_number is None:
        return None
    return EAASTHI_TO_TENDER_WARD.get(int(eaasthi_ward_number))
