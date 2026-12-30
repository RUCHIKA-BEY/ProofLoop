// Public Ward-Works Promise Layer (#/wards and #/wards/<wardNumber>).
// Read-only view backed by GET /wards/promises and GET /wards/{wardNumber}/promises.
// Never invents contractors, completion dates, verification scores, or live statistics.
import { esc } from '../services.js';
import { icon, publicTopbar, publicFooter, skeleton, heading, notice, panel, panelHead, pill, link } from '../ui.js';
import { reportMode } from '../report-gateway.js';
import { serverClient } from '../server-records.js';
import { ApiError } from '../api-client.js';

export const TENDER_SOURCE_LABEL = 'Transcribed from BBMP Hebbal Division Tender EE/HBL/TEND/04/2025-26 — not a live feed';
export const HISTORICAL_SOURCE_LABEL = 'BBMP grievance extract, Feb–May 2020 (part 8) — historical baseline, not live data';

const NOT_IN_TENDER = 'Not in tender dataset';

function fmtLakh(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '0';
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, '');
}

function stat(label, value, hint, tone = '') {
  return `<div class="stat ${tone}" role="listitem"><p class="stat-label">${esc(label)}</p><p class="stat-value">${esc(value)}</p><p class="stat-hint">${esc(hint)}</p></div>`;
}

// Live complaint counts by current state, in the order a closure is proved. Silence stays separate from verified.
const MIX = [
  ['submitted', 'm-submitted', 'Submitted'], ['inProgress', 'm-progress', 'In progress'], ['markedResolved', 'm-claimed', 'Marked resolved (claimed)'],
  ['verifiedResolved', 'm-verified', 'Verified resolved'], ['provisionallyClosedUnverified', 'm-silent', 'Closed, unverified'], ['disputed', 'm-disputed', 'Disputed']
];

function complaintMix(lc) {
  const parts = MIX.map(([key, cls, label]) => ({cls, label, n: Number(lc[key]) || 0})).filter(p => p.n > 0);
  if (!parts.length) return '<p class="micro mt">No live complaints are matched to this ward yet, so there is nothing to compare the promise against.</p>';
  return `<div class="mix" aria-hidden="true">${parts.map(p => `<i class="${p.cls}" style="flex:${p.n}"></i>`).join('')}</div>
    <ul class="mix-key">${parts.map(p => `<li><i class="${p.cls}" aria-hidden="true"></i>${esc(p.label)}: ${p.n}</li>`).join('')}</ul>`;
}

export async function renderWardWorks(root, rawWard = '') {
  const wardParam = String(rawWard || '').trim();
  const wardNum = /^\d+$/.test(wardParam) ? Number(wardParam) : null;
  if (wardParam && wardNum === null) {
    return renderError(root, 'Invalid ward number. Open the Hebbal Division wards list to pick a ward.');
  }
  const mode = await reportMode();
  if (mode !== 'backend') {
    root.innerHTML = `<div class="page">
      ${publicTopbar({ fallback: 'home' })}
      <main id="main" class="narrow wide" tabindex="-1">
        ${heading({ eyebrow: 'Ward-works promise layer', title: 'Sanctioned ward works', lead: TENDER_SOURCE_LABEL })}
        ${notice('The Ward-Works Promise Layer reads live complaint aggregates from the ProofLoop API server. Connect to the backend to load the 29 transcribed BBMP Hebbal Division tender works and live counts.', 'info', 'alert')}
        <p class="mt">${link(icon('home') + '<span>Back to home</span>', '#/home', 'secondary')}</p>
      </main>
      ${publicFooter()}
    </div>`;
    return;
  }

  root.innerHTML = `<div class="page">
    ${publicTopbar({ fallback: 'home' })}
    <main id="main" class="narrow wide" tabindex="-1">
      ${heading({ eyebrow: 'Ward-works promise layer · public transparency', title: wardNum ? `Ward ${wardNum}` : 'Hebbal Division ward promises', lead: esc(TENDER_SOURCE_LABEL) })}
      <div id="ward-works-body" role="status" aria-live="polite">${skeleton('Loading ward works and live complaint aggregates…', 3)}</div>
    </main>
    ${publicFooter()}
  </div>`;

  const body = root.querySelector('#ward-works-body');
  try {
    const http = await serverClient();
    if (wardNum !== null) {
      const d = await http.getWardPromise(wardNum);
      if (!body?.isConnected) return;
      if (!d) {
        body.innerHTML = notice(`No transcribed BBMP Hebbal Division tender works were found for ward <strong>${esc(wardNum)}</strong>. This prototype dataset covers tender wards 61–68 only.`, 'warn', 'alert')
          + `<p class="mt">${link('View all 8 Hebbal Division wards', '#/wards', 'secondary')}</p>`;
        return;
      }
      body.innerHTML = wardDetailHtml(d);
    } else {
      const data = await http.listWardPromises();
      if (!body?.isConnected) return;
      body.innerHTML = wardOverviewHtml(data);
    }
  } catch (err) {
    if (!body?.isConnected) return;
    body.innerHTML = notice(esc(err instanceof ApiError ? err.message : 'The ward-works data could not be loaded right now.'), 'error', 'alert')
      + `<p class="mt">${link('Back to home', '#/home', 'secondary')}</p>`;
  }
}

function renderError(root, msg) {
  root.innerHTML = `<div class="page">
    ${publicTopbar({ fallback: 'home' })}
    <main id="main" class="narrow wide" tabindex="-1">
      ${heading({ eyebrow: 'Ward-works promise layer', title: 'Sanctioned ward works' })}
      ${notice(esc(msg), 'warn', 'alert')}
      <p class="mt">${link('View all Hebbal Division wards', '#/wards', 'secondary')}</p>
    </main>
    ${publicFooter()}
  </div>`;
}

export function wardOverviewHtml(data) {
  const maxCost = Math.max(1, ...(data.wards || []).map(w => Number(w.totalEstCostLakh) || 0));
  const rows = (data.wards || []).map(w => {
    const lc = w.liveComplaints || {};
    const directoryTag = w.matchedInWardDirectory
      ? `<small>e-Aasthi ward ${esc(w.eAasthiWardNumber)} · ${esc(w.eAasthiWardName)}</small>`
      : '<small>Not in e-Aasthi directory</small>';
    return `<tr>
      <th scope="row"><span class="ward-link"><span class="ward-no" aria-hidden="true">${esc(w.wardNumber)}</span><span><a href="#/wards/${esc(w.wardNumber)}">Ward ${esc(w.wardNumber)} · ${esc(w.wardName)}</a>${directoryTag}</span></span></th>
      <td>${esc(w.workCount)}</td>
      <td>₹${esc(fmtLakh(w.totalEstCostLakh))} lakh<span class="ward-cost" aria-hidden="true"><i style="width:${Math.round((Number(w.totalEstCostLakh) || 0) / maxCost * 100)}%"></i></span></td>
      <td>${esc(lc.total ?? 0)}</td>
      <td>${lc.verifiedResolved ? pill(lc.verifiedResolved, 'green', 'check') : '0'}</td>
      <td>${lc.disputed ? pill(lc.disputed, 'red', 'alert') : '0'}</td>
    </tr>`;
  }).join('');
  const unassigned = data.unassignedWardComplaints || {};
  return `
    ${notice(`<strong>${esc(data.sourceLabel || TENDER_SOURCE_LABEL)}.</strong> Tender date: ${esc(data.tenderDate || 'not recorded')} · Bid due: ${esc(data.bidDue || 'not recorded')}. Award details (contractor, completion date, verification score) are not in the public tender document.`, 'info', 'file')}
    ${notice(`<strong>${esc(data.liveDataLabel || 'Live ProofLoop complaint counts — includes synthetic demo complaints')}.</strong> ${esc(data.numberingNote || '')}`, 'warn', 'alert', 'mt')}
    <div class="stats mt" role="list" data-count="3">
      ${stat('Sanctioned works', data.totalWorks, 'BBMP Hebbal Division tender')}
      ${stat('Estimated sanctioned amount', `₹${fmtLakh(data.totalEstCostLakh)} lakh`, 'Never actual expenditure', 'stat-coral')}
      ${stat('Unassigned-ward complaints', unassigned.total ?? 0, 'Not matched to any ward', 'stat-navy')}
    </div>
    ${panel(`${panelHead('Hebbal Division tender wards (61–68)', `<span class="pill">${esc(data.tenderRef)}</span>`, 'Open a ward for works and baseline')}
      <div class="table-wrap"><table class="data-table ward-table">
        <caption class="sr-only">Hebbal Division tender wards summary</caption>
        <thead><tr><th scope="col">Ward</th><th scope="col">Works</th><th scope="col">Estimated sanctioned amount</th><th scope="col">Live complaints</th><th scope="col">Verified resolved</th><th scope="col">Disputed</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>`, 'panel-flush mt')}
    <p class="micro mt">${esc(data.historicalSourceLabel || HISTORICAL_SOURCE_LABEL)}. Individual ward pages keep historical Feb–May 2020 grievance aggregates strictly separate from live ProofLoop counts.</p>`;
}

export function wardDetailHtml(d) {
  const lc = d.liveComplaints || {};
  const worksRows = (d.works || []).map(w => `<tr>
    <td><span class="code-inline work-id">${esc(w.id)}</span></td>
    <td>${esc(w.work)}</td>
    <td>₹${esc(fmtLakh(w.estCostLakh))} lakh</td>
    <td>${esc(w.contractorLabel || NOT_IN_TENDER)}</td>
    <td>${esc(w.completionDateLabel || NOT_IN_TENDER)}</td>
    <td>${esc(w.verificationScoreLabel || NOT_IN_TENDER)}</td>
  </tr>`).join('');
  const hist = d.historicalBaseline || {};
  const histHtml = hist.available
    ? `<div class="stats" role="list">
        ${stat('Historical grievances', hist.total ?? 0, 'Part 8 extract total')}
        ${stat('Closed (2020)', hist.status?.Closed ?? 0, 'BBMP status label')}
        ${stat('Resolved (2020)', hist.status?.Resolved ?? 0, 'BBMP status label')}
        ${stat('Rejected (2020)', hist.status?.Rejected ?? 0, 'BBMP status label')}
      </div>
      ${Array.isArray(hist.topCategories) && hist.topCategories.length ? `<p class="micro mt"><strong>Top categories (Feb–May 2020):</strong> ${hist.topCategories.map(c => `${esc(c.category)} (${esc(c.count)})`).join(' · ')}</p>` : ''}
      <p class="micro mt">${esc(hist.note || '')}</p>`
    : notice(esc(hist.note || 'This ward is not present in the Feb–May 2020 part-8 grievance extract.'), 'info', 'alert');

  return `
    <p class="wards-back"><a class="inline-link" href="#/wards">${icon('back')}<span>All Hebbal Division wards</span></a></p>
    <h2>Ward ${esc(d.wardNumber)} · ${esc(d.wardName)}</h2>
    ${d.matchedInWardDirectory
      ? `<p class="micro">Matched to e-Aasthi ward <strong>${esc(d.eAasthiWardNumber)} · ${esc(d.eAasthiWardName)}</strong> for live ProofLoop complaint aggregation.</p>`
      : notice(`<strong>Ward not in e-Aasthi directory:</strong> ${esc(d.liveDataLabel || '')}`, 'warn', 'alert', 'mt')}
    <section class="panel promise mt" aria-label="Promise reveal" data-promise-reveal>
      <p class="eyebrow">Promise reveal · estimated sanctioned amount vs live complaints</p>
      <p class="lead"><strong>${esc(d.promiseReveal)}</strong></p>
      <div class="promise-proof">
        <div class="promise-side"><p>The promise</p><strong>₹${esc(fmtLakh(d.totalEstCostLakh))} lakh</strong><p>Estimated sanctioned amount across ${esc(d.workCount)} ${Number(d.workCount) === 1 ? 'work' : 'works'}, not money spent</p></div>
        <span class="promise-link">${icon('forward')}</span>
        <div class="promise-side"><p>The proof so far</p><strong>${lc.total ? `${esc(lc.verifiedResolved ?? 0)} of ${esc(lc.total)} verified` : 'Nothing to verify yet'}</strong>${complaintMix(lc)}</div>
      </div>
      <p class="micro">${esc(d.sourceLabel || TENDER_SOURCE_LABEL)}</p>
      <p class="micro">${esc(d.liveDataLabel || 'Live ProofLoop complaint counts — includes synthetic demo complaints')}</p>
    </section>
    <div class="stats mt" role="list" data-count="6">
      ${stat('Submitted', lc.submitted ?? 0, 'Current status: Submitted')}
      ${stat('In progress', lc.inProgress ?? 0, 'Under review / assigned / active', 'stat-navy')}
      ${stat('Marked resolved', lc.markedResolved ?? 0, 'Claimed, awaiting check')}
      ${stat('Verified resolved', lc.verifiedResolved ?? 0, 'Confirmed closure', 'stat-green')}
      ${stat('Provisionally closed-unverified', lc.provisionallyClosedUnverified ?? 0, 'Silence is not verification', 'stat-coral')}
      ${stat('Disputed', lc.disputed ?? 0, 'Awaiting supervisor review', 'stat-red')}
    </div>
    ${panel(`${panelHead(`Sanctioned works (${esc(d.workCount)})`, pill(`Estimated sanctioned amount: ₹${fmtLakh(d.totalEstCostLakh)} lakh`, 'navy'), d.tenderRef)}
      <p class="micro panel-pad">Estimated sanctioned amount only — not actual expenditure, released funds, or utilisation. Missing tender award fields are shown honestly as “${NOT_IN_TENDER}”.</p>
      <div class="table-wrap"><table class="data-table">
        <caption class="sr-only">Sanctioned works for ward ${esc(d.wardNumber)}</caption>
        <thead><tr><th scope="col">ID</th><th scope="col">Work description</th><th scope="col">Estimated sanctioned cost</th><th scope="col">Contractor</th><th scope="col">Completion date</th><th scope="col">Verification score</th></tr></thead>
        <tbody>${worksRows}</tbody>
      </table></div>`, 'panel-flush mt')}
    <section class="panel historical mt" aria-labelledby="historical-baseline-title" data-historical-baseline>
      ${panelHead('Historical grievance baseline (separate from live counts)', pill('Feb–May 2020', 'neutral', 'clock'), 'Historical baseline')}
      <p class="micro" id="historical-baseline-title"><strong>${esc(hist.sourceLabel || HISTORICAL_SOURCE_LABEL)}</strong>${hist.wardNameInExtract ? ` · Ward name in extract: ${esc(hist.wardNameInExtract)}` : ''}</p>
      <div class="mt">${histHtml}</div>
    </section>
    <p class="micro mt">${esc(d.numberingNote || '')}</p>`;
}
