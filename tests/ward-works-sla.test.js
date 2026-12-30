// Task 5 frontend tests: Ward-Works Promise Layer & SLA Priority Engine clients, allowlists,
// mandatory disclaimers, historical baseline separation, and privacy guards.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createApiClient } from '../dist/api-client.js';
import { wardOverviewHtml, wardDetailHtml, TENDER_SOURCE_LABEL, HISTORICAL_SOURCE_LABEL } from '../dist/views/ward-works.js';

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' }
  });
}

test('ward promises overview and detail render honest labels, null award fields, and separate historical strip', () => {
  const overview = wardOverviewHtml({
    tenderRef: 'EE/HBL/TEND/04/2025-26',
    tenderDate: '2025-08-18',
    bidDue: '2025-09-02',
    sourceLabel: TENDER_SOURCE_LABEL,
    liveDataLabel: 'Live ProofLoop complaint counts — includes synthetic demo complaints',
    historicalSourceLabel: HISTORICAL_SOURCE_LABEL,
    numberingNote: 'Ward numbers differ between tender and e-Aasthi.',
    totalWorks: 29,
    totalEstCostLakh: 2000,
    unassignedWardComplaints: { total: 2 },
    wards: [{
      wardNumber: 61, wardName: 'Radhakrishna Temple', eAasthiWardNumber: 18,
      eAasthiWardName: 'Radhakrishna Temple Ward', matchedInWardDirectory: true,
      workCount: 4, totalEstCostLakh: 250,
      liveComplaints: { total: 1, verifiedResolved: 1, disputed: 0 }
    }]
  });
  assert.match(overview, /Transcribed from BBMP Hebbal Division Tender EE\/HBL\/TEND\/04\/2025-26 — not a live feed/);
  assert.match(overview, /includes synthetic demo complaints/);
  assert.match(overview, /Estimated sanctioned amount/);
  assert.match(overview, /₹2000 lakh/);
  assert.match(overview, /#\/wards\/61/);

  const detail = wardDetailHtml({
    wardNumber: 61, wardName: 'Radhakrishna Temple', eAasthiWardNumber: 18,
    eAasthiWardName: 'Radhakrishna Temple Ward', matchedInWardDirectory: true,
    tenderRef: 'EE/HBL/TEND/04/2025-26', sourceLabel: TENDER_SOURCE_LABEL,
    liveDataLabel: 'Live ProofLoop complaint counts — includes synthetic demo complaints',
    numberingNote: 'Different numbering.', workCount: 1, totalEstCostLakh: 250,
    promiseReveal: '₹250 lakh sanctioned for this ward — 1 complaints, 1 verified resolved',
    liveComplaints: { submitted: 0, inProgress: 0, markedResolved: 0, verifiedResolved: 1, provisionallyClosedUnverified: 0, disputed: 0 },
    works: [{
      id: 'W61-01', work: 'Roads and drains', estCostLakh: 80,
      contractorLabel: 'Not in tender dataset',
      completionDateLabel: 'Not in tender dataset',
      verificationScoreLabel: 'Not in tender dataset'
    }],
    historicalBaseline: {
      available: true, sourceLabel: HISTORICAL_SOURCE_LABEL,
      wardNameInExtract: 'Radhakrishna Temple', total: 128,
      status: { Closed: 113, Resolved: 7, Rejected: 8 },
      topCategories: [{ category: 'Electrical', count: 46 }],
      note: 'Historical only.'
    }
  });
  assert.match(detail, /₹250 lakh sanctioned for this ward — 1 complaints, 1 verified resolved/);
  assert.match(detail, /Not in tender dataset/);
  assert.match(detail, /data-historical-baseline/);
  assert.match(detail, /BBMP grievance extract, Feb–May 2020 \(part 8\) — historical baseline, not live data/);
});

test('api-client public SLA adapter drops extra internal fields', async () => {
  const http = createApiClient({
    baseUrl: 'https://example.test/api/v1',
    fetchImpl: async () => jsonResponse({
      complaintId: 'NCL-2026-ABC123',
      priorityBand: 'Critical',
      targetHours: 4,
      targetLabel: '4 hours (prototype target for Critical)',
      slaState: 'breached',
      breached: true,
      frozenAtClosure: false,
      elapsedLabel: '12 hours',
      disclaimer: 'Illustrative prototype targets — not official BBMP deadlines.',
      note: 'Not rejected or closed.',
      wardLink: { available: true, tenderWardNumber: 61, tenderWardName: 'Radhakrishna Temple' },
      // Malicious / accidental extra internal fields that must be stripped
      priorityScore: 92,
      factors: [{ id: 'secret' }],
      assignmentBounceCount: 3,
      staffEmail: 'secret@example.org',
      claimCode: 'SECRET'
    })
  });
  const out = await http.getPublicSla('NCL-2026-ABC123');
  assert.equal(out.priorityBand, 'Critical');
  assert.equal(out.breached, true);
  assert.equal(out.wardLink.tenderWardNumber, 61);
  assert.equal('priorityScore' in out, false);
  assert.equal('factors' in out, false);
  assert.equal('assignmentBounceCount' in out, false);
  assert.equal('staffEmail' in out, false);
  assert.equal('claimCode' in out, false);
});

test('api-client staff priority queue and supervisor department SLA send bearer token in header only', async () => {
  const calls = [];
  const http = createApiClient({
    baseUrl: 'https://example.test/api/v1',
    fetchImpl: async (url, init) => {
      calls.push({ url, auth: init.headers.Authorization });
      if (url.includes('/priority-queue')) {
        return jsonResponse({
          algorithmVersion: 'sla-priority-v1',
          priorityDisclaimer: 'Prototype priority score — illustrative operational prioritisation, not an official BBMP rating.',
          slaDisclaimer: 'Illustrative prototype targets — not official BBMP deadlines.',
          summary: { total: 1, breached: 1, approaching: 0, withinTarget: 0, criticalHigh: 1 },
          total: 1,
          items: [{
            id: 'NCL-2026-XYZ999', title: 'Pothole', category: 'Potholes', area: 'Hebbal',
            status: 'Submitted', department: 'Roads', wardLabel: 'Ward 21 · Hebbal',
            priorityScore: 81.5, priorityBand: 'Critical', targetHours: 4,
            targetLabel: '4 hours (prototype target for Critical)', slaState: 'breached',
            breached: true, frozenAtClosure: false, elapsedHours: 10, elapsedLabel: '10 hours',
            hoursOverTarget: 6, explanation: 'Critical priority — 10 hours elapsed.',
            assignmentBounceCount: 2,
            escalationNotice: 'ESCALATION NOTICE\nGenerated escalation notice — not sent.',
            escalationNoticeLabel: 'Generated escalation notice — not sent.',
            factors: []
          }]
        });
      }
      return jsonResponse({
        algorithmVersion: 'sla-priority-v1',
        slaDisclaimer: 'Illustrative prototype targets — not official BBMP deadlines.',
        totals: { total: 1, breached: 1, approaching: 0, withinTarget: 0, criticalHigh: 1 },
        departments: [{ department: 'Roads', total: 1, breached: 1, approaching: 0, withinTarget: 0, criticalHigh: 1 }]
      });
    }
  });
  const q = await http.getStaffPriorityQueue('tok_staff_1');
  const d = await http.getSupervisorDepartmentSla('tok_staff_1');
  assert.equal(q.items[0].escalationNoticeLabel, 'Generated escalation notice — not sent.');
  assert.equal(q.items[0].assignmentBounceCount, 2);
  assert.equal(d.totals.breached, 1);
  assert.equal(calls[0].auth, 'Bearer tok_staff_1');
  assert.equal(calls[1].auth, 'Bearer tok_staff_1');
});
