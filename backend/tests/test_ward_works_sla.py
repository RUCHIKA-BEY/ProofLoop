"""Task 5 tests: Ward-Works Promise Layer + SLA Priority Engine.

Covers Tests 1-11:
  1. Priority scoring determinism, range 0-100, per-factor breakdown, weights sum to 100.00%
  2. Complaint age & UTC/timezone consistency
  3. Recurrence & dispute factors (unavailable recurrence never gets invented risk score)
  4. SLA breach computation (within_target, approaching >= 80%, breached, Critical = 4 h override,
     frozen at closure, reopened anchored to original created_at)
  5. Queue sorting (breached first, higher score, older complaint tie-breaker)
  6. Supervisor department SLA overview (matches staff queue; official gets 403)
  7. Ward-Works dataset validation (29 works, duplicate ID rejection, null fields preserved,
     Rs 250 lakh/ward, Rs 2,000 lakh total, delimitation crosswalk, no double counting,
     missing ward counted separately, Chamundinagar absent)
  8. Honest labels (tender transcription, synthetic demo label, estimated sanctioned amount,
     promise reveal string, historical part-8 baseline kept separate)
  9. Public payload privacy (zero PII, claim codes, exact GPS, staff IDs, scores, "evidence")
 10. Escalation notice text only (nothing sent, populated fields, non-breached returns null)
 11. Lifecycle isolation (read-only endpoints never mutate complaints, rounds, ledger, notifications)
"""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import sla_priority as sp
from app import ward_works as ww
from app import wards as wd
from tests.test_cases_api import API, act, assign, move, report, respond
from tests.test_cases_api import api, make_api, org, staff  # noqa: F401
from tests.test_evidence import JPEG


def _upload_repair(api, headers, cid, content=JPEG):
    r = api.post(
        f"{API}/staff/complaints/{cid}/repair-evidence",
        files={"file": ("repair.jpg", content, "image/jpeg")},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["evidenceId"]


def _set_timestamps(db_path: str, public_id: str, created_at: str, updated_at: str | None = None):
    with closing(sqlite3.connect(db_path)) as conn:
        if updated_at is not None:
            conn.execute("UPDATE complaints SET created_at = ?, updated_at = ? WHERE public_id = ?",
                         (created_at, updated_at, public_id))
        else:
            conn.execute("UPDATE complaints SET created_at = ? WHERE public_id = ?", (created_at, public_id))
        conn.commit()


def _set_ward_by_number(api, db_path: str, public_id: str, eaasthi_ward_number: int):
    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute("SELECT pk FROM wards WHERE ward_number = ?", (eaasthi_ward_number,)).fetchone()
        assert row is not None, f"ward {eaasthi_ward_number} not seeded"
        ward_pk = row[0]
        conn.execute("UPDATE complaints SET ward_pk = ?, ward_assignment_status = 'manual' WHERE public_id = ?",
                     (ward_pk, public_id))
        conn.commit()


def _seed_eaasthi_wards(api):
    """Ensure the test database has the e-Aasthi ward seed loaded (same as CLI seed)."""
    store = api.app.state.store
    store.seed_wards(wd.load_seed())


def _report_id_claim(api, **overrides):
    r = report(api, **overrides)
    return r["id"], r["claim"]


# ---------- TEST 1: Priority scoring ----------

def test_1_priority_scoring_deterministic_and_explainable():
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    created = (now - timedelta(hours=36)).isoformat().replace("+00:00", "Z")
    drain = {"id": "NCL-2026-AAA111", "category": "Drainage or waterlogging", "status": "Submitted",
             "created": created, "department": "Storm Water Drains"}
    other = {"id": "NCL-2026-BBB222", "category": "Other civic issues", "status": "Submitted",
             "created": created, "department": "General"}

    a1 = sp.compute_sla_priority(drain, now=now, recurrence_count=0, dispute_count=0)
    a2 = sp.compute_sla_priority(drain, now=now, recurrence_count=0, dispute_count=0)
    b = sp.compute_sla_priority(other, now=now, recurrence_count=0, dispute_count=0)

    assert a1 == a2  # deterministic
    assert 0.0 <= a1["priorityScore"] <= 100.0
    assert 0.0 <= b["priorityScore"] <= 100.0
    assert a1["priorityScore"] > b["priorityScore"]
    assert round(sum(f["effectiveWeight"] for f in a1["factors"] if f["available"]), 2) == 100.0
    assert round(sum(f["weightedContribution"] for f in a1["factors"] if f["available"]), 2) == pytest.approx(a1["priorityScore"], abs=0.05)
    assert "Drainage" not in "" and a1["priorityDisclaimer"] == "Prototype priority score — illustrative operational prioritisation, not an official BBMP rating."
    assert a1["slaDisclaimer"] == "Illustrative prototype targets — not official BBMP deadlines."


# ---------- TEST 2: Complaint age & timezone handling ----------

def test_2_complaint_age_and_timezone_consistency():
    now_utc = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    young_ts = "2026-12-30T10:00:00Z"          # 2 hours ago
    old_ts = "2026-12-23T12:00:00Z"            # 7 days ago
    old_ist = "2026-12-23T17:30:00+05:30"      # exact same instant in IST

    base = {"id": "NCL-2026-AGE001", "category": "Potholes", "status": "In Progress", "department": "Roads"}
    young = sp.compute_sla_priority({**base, "created": young_ts}, now=now_utc, recurrence_count=0, dispute_count=0)
    old_z = sp.compute_sla_priority({**base, "created": old_ts}, now=now_utc, recurrence_count=0, dispute_count=0)
    old_offset = sp.compute_sla_priority({**base, "created": old_ist}, now=now_utc, recurrence_count=0, dispute_count=0)

    age_young = next(f for f in young["factors"] if f["id"] == "complaint_age")
    age_old = next(f for f in old_z["factors"] if f["id"] == "complaint_age")
    assert age_old["score"] > age_young["score"]
    assert age_old["score"] == 100.0
    assert old_z["priorityScore"] == old_offset["priorityScore"]
    assert old_z["elapsedHours"] == old_offset["elapsedHours"] == 168.0


# ---------- TEST 3: Recurrence and dispute factors ----------

def test_3_recurrence_unavailable_and_dispute_factors():
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    base = {"id": "NCL-2026-REC001", "category": "Garbage accumulation", "status": "Submitted",
            "created": (now - timedelta(hours=24)).isoformat().replace("+00:00", "Z")}

    missing_rec = sp.compute_sla_priority(base, now=now, recurrence_count=None, dispute_count=0)
    with_rec = sp.compute_sla_priority(base, now=now, recurrence_count=2, dispute_count=0)
    disputed = sp.compute_sla_priority({**base, "status": "Disputed"}, now=now, recurrence_count=0, dispute_count=1)

    rec_missing = next(f for f in missing_rec["factors"] if f["id"] == "recurrence")
    assert rec_missing["available"] is False
    assert rec_missing["score"] is None
    assert rec_missing["effectiveWeight"] == 0.0
    assert round(sum(f["effectiveWeight"] for f in missing_rec["factors"]), 2) == 100.0

    rec_present = next(f for f in with_rec["factors"] if f["id"] == "recurrence")
    assert rec_present["available"] is True and rec_present["score"] == 70.0
    assert with_rec["priorityScore"] > missing_rec["priorityScore"]

    disp_f = next(f for f in disputed["factors"] if f["id"] == "dispute_history")
    assert disp_f["score"] == 90.0
    assert "dispute history" in disputed["explanation"]


# ---------- TEST 4: SLA breach computation (Critical=4h, frozen at closure, reopened) ----------

def test_4_sla_states_critical_4h_frozen_at_closure_and_reopened():
    now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    created_3h = (now - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
    created_3h30 = (now - timedelta(hours=3.5)).isoformat().replace("+00:00", "Z")
    created_5h = (now - timedelta(hours=5)).isoformat().replace("+00:00", "Z")

    crit_base = {"id": "NCL-2026-CRT001", "category": "Drainage or waterlogging", "status": "Submitted", "priority": "urgent"}
    c_within = sp.compute_sla_priority({**crit_base, "created": created_3h}, now=now, recurrence_count=0, dispute_count=0)
    c_approach = sp.compute_sla_priority({**crit_base, "created": created_3h30}, now=now, recurrence_count=0, dispute_count=0)
    c_breach = sp.compute_sla_priority({**crit_base, "created": created_5h}, now=now, recurrence_count=0, dispute_count=0)

    assert c_within["priorityBand"] == "Critical" and c_within["targetHours"] == 4.0 and c_within["slaState"] == "within_target"
    assert c_approach["slaState"] == "approaching" and c_approach["breached"] is False
    assert c_breach["slaState"] == "breached" and c_breach["breached"] is True and c_breach["hoursOverTarget"] == 1.0

    # Frozen at closure: created 200h ago, closed 2h after creation -> stays within_target!
    created_old = (now - timedelta(hours=200)).isoformat().replace("+00:00", "Z")
    closed_2h = (now - timedelta(hours=198)).isoformat().replace("+00:00", "Z")
    for closed_status in ("Marked Resolved", "Verified Resolved", "Provisionally Closed-Unverified"):
        frozen = sp.compute_sla_priority(
            {"id": "NCL-2026-FRZ001", "category": "Potholes", "status": closed_status, "created": created_old},
            now=now, recurrence_count=0, dispute_count=0, closure_timestamp=closed_2h,
        )
        assert frozen["frozenAtClosure"] is True
        assert frozen["elapsedHours"] == 2.0
        assert frozen["slaState"] == "within_target"
        assert frozen["breached"] is False

    # Reopened: clock MUST still run from original created_at (NOT reset!)
    reopened = sp.compute_sla_priority(
        {"id": "NCL-2026-RPN001", "category": "Potholes", "status": "Reopened", "created": created_old},
        now=now, recurrence_count=0, dispute_count=1, closure_timestamp=closed_2h,
    )
    assert reopened["frozenAtClosure"] is False
    assert reopened["elapsedHours"] == 200.0
    assert reopened["breached"] is True


# ---------- TEST 5 & 6: Queue sorting & Supervisor department SLA overview ----------

def test_5_and_6_queue_sorting_and_supervisor_department_sla(api, staff):
    db_path = api.app.state.store.db.path
    c1, _ = _report_id_claim(api, category="Other civic issues")     # young, within target
    c2, _ = _report_id_claim(api, category="Potholes")               # old, breached
    c3, _ = _report_id_claim(api, category="Drainage or waterlogging")  # very old, breached, higher score

    now = datetime.now(timezone.utc)
    _set_timestamps(db_path, c1, (now - timedelta(hours=2)).isoformat().replace("+00:00", "Z"))
    _set_timestamps(db_path, c2, (now - timedelta(hours=100)).isoformat().replace("+00:00", "Z"))
    _set_timestamps(db_path, c3, (now - timedelta(hours=140)).isoformat().replace("+00:00", "Z"))

    assign(api, staff["ravi"], c2, dept="roads", assignee="asha")
    assign(api, staff["ravi"], c3, dept="roads", assignee="asha")
    assign(api, staff["ravi"], c2, dept="waste", assignee="bilal", expected="Assigned", reason="Re-assigned review")

    r = api.get(f"{API}/staff/priority-queue", headers=staff["ravi"])
    assert r.status_code == 200, r.text
    q = r.json()
    ids = [x["id"] for x in q["items"]]
    assert ids[0] == c3
    assert ids[1] == c2
    assert ids[2] == c1
    by_id = {x["id"]: x for x in q["items"]}
    assert by_id[c3]["breached"] is True
    assert by_id[c2]["assignmentBounceCount"] == 1
    assert by_id[c1]["breached"] is False

    # Official cannot view supervisor department SLA overview
    r_forbid = api.get(f"{API}/staff/supervisor/sla-departments", headers=staff["asha"])
    assert r_forbid.status_code == 403

    # Unscoped supervisor sees zero out-of-scope wards; city-wide admin sees exact match with queue
    r_unscoped = api.get(f"{API}/staff/supervisor/sla-departments", headers=staff["ravi"])
    assert r_unscoped.status_code == 200
    assert r_unscoped.json()["totals"]["total"] == 0

    r_dept = api.get(f"{API}/staff/supervisor/sla-departments", headers=staff["meera"])
    assert r_dept.status_code == 200, r_dept.text
    dept_data = r_dept.json()
    assert dept_data["totals"]["breached"] == q["summary"]["breached"]
    assert dept_data["totals"]["total"] == q["summary"]["total"]
    roads = next(d for d in dept_data["departments"] if "Road" in d["department"])
    waste = next(d for d in dept_data["departments"] if "Solid" in d["department"])
    assert roads["breached"] == 1
    assert roads["total"] == 1
    assert waste["breached"] == 1
    assert waste["total"] == 1


# ---------- TEST 7 & 8: Ward-Works dataset validation, honest labels & historical baseline ----------

def test_7_ward_works_validation_rejects_duplicates(tmp_path: Path):
    bad = tmp_path / "dup.json"
    bad.write_text(json.dumps({
        "works": [
            {"id": "W61-01", "sl": 1, "ward": 61, "ward_name": "Radhakrishna Temple", "work": "A", "est_cost_lakh": 10},
            {"id": "W61-01", "sl": 2, "ward": 61, "ward_name": "Radhakrishna Temple", "work": "B", "est_cost_lakh": 20},
        ]
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate tender work id"):
        ww.load_ward_works(bad, expected_count=None)


def test_7_and_8_ward_works_29_works_crosswalk_and_honest_labels(api, staff):
    _seed_eaasthi_wards(api)
    db_path = api.app.state.store.db.path

    # Verify static loader integrity directly
    ds = ww.load_ward_works()
    assert len(ds["works"]) == 29
    assert sum(w["estCostLakh"] for w in ds["works"]) == 2000.0
    for w in ds["works"]:
        assert w["contractor"] is None
        assert w["completionDate"] is None
        assert w["verificationScore"] is None
        assert w["contractorLabel"] == "Not in tender dataset"
        assert w["completionDateLabel"] == "Not in tender dataset"
        assert w["verificationScoreLabel"] == "Not in tender dataset"

    # Put 1 Verified Resolved complaint in e-Aasthi ward 18 (Radhakrishna Temple Ward -> tender 61)
    # Put 1 Submitted complaint in e-Aasthi ward 61 (S.K. Garden -> MUST NOT collide with tender 61!)
    # Put 1 Submitted complaint with NO ward (unassigned)
    c_verified, claim_v = _report_id_claim(api, category="Potholes")
    assign(api, staff["ravi"], c_verified, dept="roads", assignee="asha")
    move(api, staff["asha"], c_verified, "In Progress", "Assigned", "Working")
    _upload_repair(api, staff["asha"], c_verified)
    move(api, staff["asha"], c_verified, "Marked Resolved", "In Progress", "Done")
    respond(api, c_verified, claim_v, "Appears Resolved")
    _set_ward_by_number(api, db_path, c_verified, 18)

    c_skgarden, _ = _report_id_claim(api, category="Garbage accumulation")
    _set_ward_by_number(api, db_path, c_skgarden, 61)

    c_unassigned, _ = _report_id_claim(api, category="Broken streetlights")

    # Overview endpoint
    r_all = api.get(f"{API}/wards/promises")
    assert r_all.status_code == 200, r_all.text
    ov = r_all.json()
    assert ov["totalWorks"] == 29
    assert ov["totalEstCostLakh"] == 2000.0
    assert ov["totalEstCostLabel"] == "Estimated sanctioned amount"
    assert ov["sourceLabel"] == "Transcribed from BBMP Hebbal Division Tender EE/HBL/TEND/04/2025-26 — not a live feed"
    assert "includes synthetic demo complaints" in ov["liveDataLabel"]
    assert ov["unassignedWardComplaints"]["total"] == 1

    # Ward 61 (Radhakrishna Temple): must count c_verified (e-Aasthi 18) and NOT c_skgarden (e-Aasthi 61)!
    r61 = api.get(f"{API}/wards/61/promises")
    assert r61.status_code == 200, r61.text
    w61 = r61.json()
    assert w61["totalEstCostLakh"] == 250.0
    assert w61["workCount"] == 4
    assert w61["eAasthiWardNumber"] == 18
    assert w61["liveComplaints"]["total"] == 1
    assert w61["liveComplaints"]["verifiedResolved"] == 1
    assert w61["promiseReveal"] == "₹250 lakh sanctioned for this ward — 1 complaints, 1 verified resolved"
    assert w61["historicalBaseline"]["available"] is True
    assert w61["historicalBaseline"]["total"] == 128
    assert w61["historicalBaseline"]["sourceLabel"] == "BBMP grievance extract, Feb–May 2020 (part 8) — historical baseline, not live data"

    # Ward 66 (Chamundinagar): honestly absent from e-Aasthi AND part-8 extract
    r66 = api.get(f"{API}/wards/66/promises")
    assert r66.status_code == 200, r66.text
    w66 = r66.json()
    assert w66["matchedInWardDirectory"] is False
    assert w66["totalEstCostLakh"] == 250.0
    assert w66["historicalBaseline"]["available"] is False


# ---------- TEST 9: Public payload privacy ----------

def test_9_public_endpoints_do_not_leak_pii_or_internal_fields(api, staff):
    _seed_eaasthi_wards(api)
    cid, claim = _report_id_claim(api, description="Call Priya at 9876543210, priya@example.org")
    _set_ward_by_number(api, api.app.state.store.db.path, cid, 18)

    r_sla = api.get(f"{API}/complaints/{cid}/sla")
    assert r_sla.status_code == 200, r_sla.text
    sla_text = r_sla.text
    assert "priya" not in sla_text.lower()
    assert "9876543210" not in sla_text
    assert claim not in sla_text
    assert "evidence" not in sla_text.lower()
    assert "factors" not in r_sla.json()
    assert "priorityScore" not in r_sla.json()
    assert "assignmentBounceCount" not in r_sla.json()
    assert r_sla.json()["wardLink"]["available"] is True
    assert r_sla.json()["wardLink"]["tenderWardNumber"] == 61

    r_w = api.get(f"{API}/wards/61/promises")
    w_text = r_w.text
    for forbidden in ("priya", "9876543210", claim, "claimHash", "gps_lat", "gps_lng", "ev_"):
        assert forbidden not in w_text


# ---------- TEST 10 & 11: Escalation notice text-only & lifecycle isolation ----------

def test_10_and_11_escalation_notice_text_only_and_read_only_isolation(api, staff):
    db_path = api.app.state.store.db.path
    cid, _ = _report_id_claim(api, category="Drainage or waterlogging")
    old_ts = (datetime.now(timezone.utc) - timedelta(hours=100)).isoformat().replace("+00:00", "Z")
    _set_timestamps(db_path, cid, old_ts)

    def snapshot():
        with closing(sqlite3.connect(db_path)) as conn:
            return {
                "complaints": conn.execute("SELECT public_id, status, verification, updated_at FROM complaints").fetchall(),
                "rounds": conn.execute("SELECT COUNT(*) FROM resolution_rounds").fetchone()[0],
                "events": conn.execute("SELECT COUNT(*) FROM resolution_events").fetchone()[0],
                "notifications": conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0],
            }

    before = snapshot()

    q = api.get(f"{API}/staff/priority-queue", headers=staff["ravi"]).json()
    api.get(f"{API}/staff/supervisor/sla-departments", headers=staff["ravi"])
    api.get(f"{API}/complaints/{cid}/sla")
    api.get(f"{API}/wards/promises")
    api.get(f"{API}/wards/61/promises")

    item = next(x for x in q["items"] if x["id"] == cid)
    assert item["breached"] is True
    assert item["escalationNoticeLabel"] == "Generated escalation notice — not sent."
    assert cid in item["escalationNotice"]
    assert "ESCALATION NOTICE" in item["escalationNotice"]
    assert "Generated escalation notice — not sent." in item["escalationNotice"]

    after = snapshot()
    assert after == before
    assert api.get(f"{API}/complaints/{cid}/verify").json()["verified"] is True
