"""Task 6 regression tests: closure integrity across resolution rounds.

Reproduces and guards exactly three lifecycle defects:
  1. Cross-round repair-evidence reuse after reopening.
  2. Premature provisional closure before the seven-day citizen response window.
  3. Citizen confirmation bypassing an outstanding human-inspection flag on the active round.
"""

import io
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageDraw
import pytest

from app import store as store_mod
from tests.test_cases_api import API, act, assign, move, report, respond
from tests.test_cases_api import api, make_api, org, staff  # noqa: F401
from tests.test_evidence import JPEG


def _make_scene_jpeg(variant: str) -> bytes:
    img = Image.new("RGB", (480, 360), color=(140, 145, 150))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(0, 0), (480, 110)], fill=(120, 175, 230))
    draw.rectangle([(0, 110), (480, 360)], fill=(115, 115, 120))
    draw.rectangle([(20, 40), (110, 210)], fill=(180, 95, 70))
    draw.rectangle([(370, 50), (460, 220)], fill=(70, 140, 85))
    if variant == "before":
        draw.ellipse([(160, 130), (320, 240)], fill=(30, 28, 25), outline=(70, 65, 60), width=6)
        draw.ellipse([(190, 155), (290, 215)], fill=(15, 15, 15))
    else:
        draw.rectangle([(155, 125), (325, 245)], fill=(108, 112, 118), outline=(142, 146, 150), width=3)
        for dx in range(165, 320, 18):
            draw.line([(dx, 130), (dx, 240)], fill=(96, 100, 106), width=2)
        for dy in range(135, 240, 18):
            draw.line([(160, dy), (320, dy)], fill=(122, 126, 132), width=1)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _upload_repair(api, headers, cid, content=JPEG, **extra_data):
    data = {k: str(v) for k, v in extra_data.items() if v is not None}
    if "lat" in data and "lng" in data and "sourceType" not in data:
        data["sourceType"] = "gps"
    r = api.post(
        f"{API}/staff/complaints/{cid}/repair-evidence",
        files={"file": ("repair.jpg", content, "image/jpeg")},
        data=data or None,
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["evidenceId"]


def _create_in_progress(api, staff, img_bytes=JPEG):
    receipt = report(api)
    cid = receipt["id"]
    assign(api, staff["ravi"], cid, dept="roads", assignee="asha")
    move(api, staff["asha"], cid, "In Progress", "Assigned", "Work started")
    return receipt


def _create_with_original(api, staff, orig_bytes):
    from tests.test_complaints import payload
    receipt = api.post(f"{API}/complaints", json=payload()).json()
    cid = receipt["id"]
    up = api.post(
        f"{API}/complaints/{cid}/evidence",
        files={"file": ("orig.jpg", orig_bytes, "image/jpeg")},
        headers={"Authorization": "Bearer " + receipt["uploadToken"]},
    )
    assert up.status_code == 201, up.text
    assign(api, staff["ravi"], cid, dept="roads", assignee="asha")
    move(api, staff["asha"], cid, "In Progress", "Assigned", "Work started")
    return receipt


def _shift_utc(iso_ts: str, **delta_kwargs) -> str:
    dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00")) + timedelta(**delta_kwargs)
    return store_mod.iso(dt)


# =====================================================================
# DEFECT 1 — Require new repair evidence after reopening
# =====================================================================

def test_d1_a_b_c_old_round_evidence_cannot_close_reopened_round(api, staff):
    rec = _create_in_progress(api, staff)
    cid, claim = rec["id"], rec["claim"]

    ev1 = _upload_repair(api, staff["asha"], cid, _make_scene_jpeg("after"))
    move(api, staff["asha"], cid, "Marked Resolved", "In Progress", "Round 1 repair")

    # Citizen disputes; supervisor upholds -> Reopened.
    respond(api, cid, claim, "Still Present")
    act(api, staff["ravi"], f"/complaints/{cid}/dispute-decision",
        {"decision": "uphold", "reason": "Issue still visible", "expectedStatus": "Disputed"})

    # Test A: attempting closure without uploading new evidence after reopening MUST be rejected.
    blocked = act(
        api, staff["asha"], f"/complaints/{cid}/transitions",
        {"to": "Marked Resolved", "expectedStatus": "Reopened", "explanation": "Reusing round 1 photo"},
        expect=409,
    )
    assert blocked["error"]["code"] == "repair_evidence_required"

    # allowedActions must not offer Marked Resolved until fresh repair evidence is uploaded.
    detail = api.get(f"{API}/staff/complaints/{cid}", headers=staff["asha"]).json()
    assert not any(a.get("to") == "Marked Resolved" for a in detail["allowedActions"])

    # Test B: upload new repair photo after reopening -> closure claim succeeds.
    ev2 = _upload_repair(api, staff["asha"], cid, JPEG + b"\x01\x02\x03")
    round2 = move(api, staff["asha"], cid, "Marked Resolved", "Reopened", "Round 2 fresh repair")
    assert round2["status"] == "Marked Resolved"
    assert len(round2["resolutionRounds"]) == 2

    # Test C: historical Round 1 evidence preserved and NOT reused in Round 2.
    r1, r2 = round2["resolutionRounds"]
    assert r1["roundNumber"] == 1
    assert r1["evidenceIds"] == [ev1]
    assert r2["roundNumber"] == 2
    assert r2["evidenceIds"] == [ev2]
    assert ev1 not in r2["evidenceIds"]


def test_d1_d_client_timestamp_or_round_cannot_spoof_reopened_eligibility(api, staff):
    rec = _create_in_progress(api, staff)
    cid, claim = rec["id"], rec["claim"]

    # Upload ev1 and ALSO an unpinned repair photo BEFORE reopening.
    ev1 = _upload_repair(api, staff["asha"], cid, JPEG)
    ev_pre_reopen = _upload_repair(api, staff["asha"], cid, JPEG + b"\xaa\xbb")
    move(api, staff["asha"], cid, "Marked Resolved", "In Progress", "Round 1")

    respond(api, cid, claim, "Still Present")
    act(api, staff["ravi"], f"/complaints/{cid}/dispute-decision",
        {"decision": "uphold", "reason": "Reopened", "expectedStatus": "Disputed"})

    # Neither ev1 nor ev_pre_reopen (uploaded before reopening) may satisfy Round 2.
    blocked = act(
        api, staff["asha"], f"/complaints/{cid}/transitions",
        {"to": "Marked Resolved", "expectedStatus": "Reopened", "explanation": "Should fail"},
        expect=409,
    )
    assert blocked["error"]["code"] == "repair_evidence_required"

    # Extra round/upload-time form fields are rejected (422) — client cannot spoof eligibility.
    spoof = api.post(
        f"{API}/staff/complaints/{cid}/repair-evidence",
        files={"file": ("repair.jpg", JPEG + b"\xcc\xdd", "image/jpeg")},
        data={"roundNumber": "1", "uploadedAt": "2020-01-01T00:00:00Z"},
        headers=staff["asha"],
    )
    assert spoof.status_code == 422

    # Even with a fabricated old capturedAt, the server records its own upload time & event sequence.
    ev_new = _upload_repair(
        api, staff["asha"], cid, JPEG + b"\xcc\xdd",
        capturedAt="2020-01-01T00:00:00Z",
    )
    round2 = move(api, staff["asha"], cid, "Marked Resolved", "Reopened", "Round 2 with server-side upload")
    r2 = round2["resolutionRounds"][1]
    assert r2["evidenceIds"] == [ev_new]
    assert ev1 not in r2["evidenceIds"]
    assert ev_pre_reopen not in r2["evidenceIds"]


# =====================================================================
# DEFECT 2 — Enforce seven-day citizen response window
# =====================================================================

def test_d2_a_b_c_provisional_close_enforces_seven_day_window(api, staff, monkeypatch):
    rec = _create_in_progress(api, staff)
    cid = rec["id"]
    _upload_repair(api, staff["asha"], cid, _make_scene_jpeg("after"))
    case = move(api, staff["asha"], cid, "Marked Resolved", "In Progress", "Claimed closure")
    window_end = case["resolutionRounds"][0]["confirmationWindowEndsAt"]
    assert window_end is not None

    # Test A: immediate attempt right after closure claim MUST be rejected.
    imm = act(
        api, staff["ravi"], f"/complaints/{cid}/provisional-close",
        {"reason": "Too early", "expectedStatus": "Marked Resolved"},
        expect=409,
    )
    assert imm["error"]["code"] == "confirmation_window_not_elapsed"
    assert window_end in imm["error"]["message"]

    # Test B: 1 second before the 7-day boundary MUST still be rejected.
    # (Advance both the clock and the test session expiry so auth remains valid.)
    with closing(sqlite3.connect(api.app.state.store.db.path)) as conn:
        conn.execute("UPDATE staff_sessions SET expires_at = '2099-01-01T00:00:00.000Z'")
        conn.commit()
    just_before = _shift_utc(window_end, seconds=-1)
    monkeypatch.setattr(store_mod, "utc_now", lambda: just_before)
    before = act(
        api, staff["ravi"], f"/complaints/{cid}/provisional-close",
        {"reason": "One second early", "expectedStatus": "Marked Resolved"},
        expect=409,
    )
    assert before["error"]["code"] == "confirmation_window_not_elapsed"

    # Test C: exactly at the 7-day boundary MUST be accepted.
    monkeypatch.setattr(store_mod, "utc_now", lambda: window_end)
    ok = act(
        api, staff["ravi"], f"/complaints/{cid}/provisional-close",
        {"reason": "Seven full days elapsed with no citizen response", "expectedStatus": "Marked Resolved"},
    )
    assert ok["status"] == "Provisionally Closed-Unverified"
    assert ok["verification"] == "Unconfirmed"


def test_d2_d_e_reopened_round_resets_window_from_new_claim_and_ignores_client_time(api, staff, monkeypatch):
    rec = _create_in_progress(api, staff)
    cid, claim = rec["id"], rec["claim"]
    _upload_repair(api, staff["asha"], cid, _make_scene_jpeg("after"))
    r1_claim_time = "2026-01-01T10:00:00.000Z"
    monkeypatch.setattr(store_mod, "utc_now", lambda: r1_claim_time)
    c1 = move(api, staff["asha"], cid, "Marked Resolved", "In Progress", "Round 1")
    r1_end = c1["resolutionRounds"][0]["confirmationWindowEndsAt"]

    # Move past Round 1 window, dispute, reopen, and claim Round 2 at day 10.
    r2_claim_time = "2026-01-11T10:00:00.000Z"
    monkeypatch.setattr(store_mod, "utc_now", lambda: r2_claim_time)
    respond(api, cid, claim, "Still Present")
    act(api, staff["ravi"], f"/complaints/{cid}/dispute-decision",
        {"decision": "uphold", "reason": "Reopened on day 10", "expectedStatus": "Disputed"})
    _upload_repair(api, staff["asha"], cid, JPEG + b"\x11\x22")
    c2 = move(api, staff["asha"], cid, "Marked Resolved", "Reopened", "Round 2")
    r2_end = c2["resolutionRounds"][1]["confirmationWindowEndsAt"]
    assert r2_end != r1_end

    # Even though Round 1's window already elapsed, Round 2's window MUST block provisional close at day 12.
    monkeypatch.setattr(store_mod, "utc_now", lambda: "2026-01-13T10:00:00.000Z")
    blocked = act(
        api, staff["ravi"], f"/complaints/{cid}/provisional-close",
        {"reason": "Trying with stale Round 1 window", "expectedStatus": "Marked Resolved"},
        expect=409,
    )
    assert blocked["error"]["code"] == "confirmation_window_not_elapsed"
    assert r2_end in blocked["error"]["message"]

    # Extra client timestamp-like field in body is rejected (strict schema) and cannot spoof the clock.
    spoof = api.post(
        f"{API}/staff/complaints/{cid}/provisional-close",
        json={"reason": "Spoof", "expectedStatus": "Marked Resolved", "now": "2099-01-01T00:00:00Z"},
        headers=staff["ravi"],
    )
    assert spoof.status_code in (409, 422)

    # Once Round 2's 7-day window elapses, provisional closure succeeds.
    monkeypatch.setattr(store_mod, "utc_now", lambda: r2_end)
    ok = act(
        api, staff["ravi"], f"/complaints/{cid}/provisional-close",
        {"reason": "Round 2 7-day window elapsed", "expectedStatus": "Marked Resolved"},
    )
    assert ok["status"] == "Provisionally Closed-Unverified"


# =====================================================================
# DEFECT 3 — Require supervisor acknowledgement before citizen confirm
# =====================================================================

def test_d3_a_b_d_e_citizen_confirm_blocked_until_supervisor_acknowledges_flag(api, staff):
    same = _make_scene_jpeg("before")
    rec = _create_with_original(api, staff, same)
    cid, claim = rec["id"], rec["claim"]

    # Identical before/after photo triggers a human-inspection flag.
    _upload_repair(api, staff["asha"], cid, same, lat=13.1007, lng=77.5963)
    move(api, staff["asha"], cid, "Marked Resolved", "In Progress", "Claimed with identical photo")

    report_before = api.get(f"{API}/staff/complaints/{cid}/integrity", headers=staff["ravi"]).json()
    assert len(report_before["unacknowledgedFlags"]) == 1
    assessment_id = report_before["unacknowledgedFlags"][0]["assessmentId"]

    # Test A: citizen confirmation without supervisor acknowledgement MUST be rejected.
    blocked = respond(api, cid, claim, "Appears Resolved", expect=409)
    assert blocked["error"]["code"] == "integrity_acknowledgement_required"

    pub_after_block = api.get(f"{API}/complaints/{cid}").json()
    assert pub_after_block["status"] == "Marked Resolved"
    assert pub_after_block["verification"] == "Pending Verification"

    # Test D: unauthorised role (official) cannot acknowledge the flag.
    act(api, staff["asha"], f"/complaints/{cid}/integrity/acknowledge",
        {"assessmentId": assessment_id, "note": "Official try"}, expect=403)

    # Test B: authorised supervisor acknowledges flag -> citizen confirmation now succeeds.
    acked = act(api, staff["ravi"], f"/complaints/{cid}/integrity/acknowledge",
                {"assessmentId": assessment_id, "note": "Reviewed original and repair photos manually"})
    assert acked["unacknowledgedFlags"] == []
    assert len(acked["acknowledgements"]) == 1

    # Test E: original assessment and flag remain intact in historical record.
    orig = next(a for a in acked["assessments"] if a["assessmentId"] == assessment_id)
    assert orig["hasInspectionFlag"] is True
    assert orig["outcome"] == "flagged_for_human_inspection"
    assert orig["acknowledged"] is True

    confirmed = respond(api, cid, claim, "Appears Resolved", expect=200)
    assert confirmed["status"] == "Verified Resolved"
    assert confirmed["verification"] == "Citizen Confirmed"


def test_d3_c_unrelated_unpinned_flag_does_not_block_citizen_confirmation(api, staff):
    before_img = _make_scene_jpeg("before")
    after_img = _make_scene_jpeg("after")

    # Complaint A closes Round 1 with clean repair photo ev1 (not flagged).
    rec_a = _create_with_original(api, staff, before_img)
    cid, claim = rec_a["id"], rec_a["claim"]
    ev1 = _upload_repair(api, staff["asha"], cid, after_img, lat=13.1007, lng=77.5963)
    a_check = api.get(f"{API}/staff/complaints/{cid}/integrity", headers=staff["ravi"]).json()
    ev1_assessment = next(a for a in a_check["assessments"] if a["evidenceId"] == ev1)
    assert ev1_assessment["hasInspectionFlag"] is False, ev1_assessment
    r1 = move(api, staff["asha"], cid, "Marked Resolved", "In Progress", "Round 1 clean repair")
    assert r1["resolutionRounds"][0]["evidenceIds"] == [ev1]

    # Separate complaint B has an unacknowledged flag — must not affect complaint A.
    rec_b = _create_with_original(api, staff, before_img)
    _upload_repair(api, staff["asha"], rec_b["id"], before_img, lat=13.1007, lng=77.5963)
    b_integ = api.get(f"{API}/staff/complaints/{rec_b['id']}/integrity", headers=staff["ravi"]).json()
    assert len(b_integ["unacknowledgedFlags"]) == 1

    # Upload an UNPINNED flagged photo to complaint A after Round 1 is already frozen.
    ev_unpinned = _upload_repair(api, staff["asha"], cid, before_img, lat=13.1007, lng=77.5963)
    integ = api.get(f"{API}/staff/complaints/{cid}/integrity", headers=staff["ravi"]).json()
    assert any(a["evidenceId"] == ev_unpinned for a in integ["unacknowledgedFlags"])
    assert not any(a["evidenceId"] == ev1 for a in integ["unacknowledgedFlags"])

    # Citizen confirmation for Round 1 MUST succeed because neither complaint B's flag nor
    # ev_unpinned is pinned to Round 1.
    confirmed = respond(api, cid, claim, "Appears Resolved", expect=200)
    assert confirmed["status"] == "Verified Resolved"
    assert confirmed["verification"] == "Citizen Confirmed"
