// Shared presentation helpers. Every user-supplied string must pass through esc().
import {esc, categories} from './services.js';
import {icon, categoryIcon, resolutionState} from './presentation.js';
import {state, viewer} from './state.js';
import {navigate, currentPath} from './router.js';
import {LOGO_SRC, BRAND_NAME, brandText} from './brand.js';
import {staffSession} from './staff-session.js';

export {brandText, esc, icon, categoryIcon, resolutionState, categories};

const DATE_ZONE = 'Asia/Kolkata';
export const fmtDate = iso => iso ? new Date(iso).toLocaleDateString('en-IN', {day: 'numeric', month: 'short', year: 'numeric', timeZone: DATE_ZONE}) : 'Not recorded';
export const fmtDateTime = iso => iso ? new Date(iso).toLocaleString('en-IN', {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: DATE_ZONE}) : 'Not recorded';
export const fmtTime = iso => iso ? new Date(iso).toLocaleTimeString('en-IN', {hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: DATE_ZONE}) : '—';
export const coords = (gps, digits = 6) => gps ? `${gps.lat.toFixed(digits)}, ${gps.lng.toFixed(digits)}` : 'No coordinates';

export function btn(label, attrs = '', variant = 'secondary', extra = '') {
  return `<button type="button" class="btn btn-${variant} ${extra}" ${attrs}>${label}</button>`;
}
export function link(label, href, variant = 'secondary', extra = '') {
  return `<a class="btn btn-${variant} ${extra}" href="${href}">${label}</a>`;
}

const TONES = {neutral: '', coral: 'pill-coral', green: 'pill-green', red: 'pill-red', navy: 'pill-navy', provisional: 'pill-provisional'};
export function pill(text, tone = 'neutral', iconName = '') {
  return `<span class="pill ${TONES[tone] ?? ''}">${iconName ? icon(iconName, 'pill-icon') : ''}<span>${esc(text)}</span></span>`;
}
export function statusPill(status) {
  const map = {
    'Submitted': ['neutral', 'file'], 'Under Review': ['navy', 'eye'], 'Assigned': ['navy', 'user'],
    'Under Construction': ['coral', 'wrench'], 'Work Completed': ['neutral', 'check'], 'Verification In Progress': ['neutral', 'eye'], 'On Hold': ['neutral', 'clock'],
    'In Progress': ['coral', 'wrench'], 'Reopened': ['red', 'refresh'],
    'Marked Resolved': ['navy', 'clock'], 'Verified Resolved': ['green', 'check'],
    'Disputed': ['red', 'alert'], 'Provisionally Closed-Unverified': ['provisional', 'clock']
  };
  const [tone, ic] = map[status] || ['neutral', 'flag'];
  return pill(status, tone, ic);
}
export function verificationPill(v) {
  const map = {
    'Pending Verification': ['neutral', 'clock'], 'Citizen Confirmed': ['green', 'check'],
    'Disputed': ['red', 'alert'], 'Reinspection Required': ['coral', 'refresh'],
    'Unconfirmed': ['provisional', 'clock']
  };
  const [tone, ic] = map[v] || ['neutral', 'flag'];
  return pill(v, tone, ic);
}
function witness(iconName, name, statePill, tone) {
  return `<li class="witness" data-state="${tone}"><span class="witness-icon">${icon(iconName)}</span><strong>${name}</strong>${statePill}</li>`;
}
/** Lifecycle and verification side by side; one badge when both say the same thing (Disputed). */
export const statePills = (status, verification) => statusPill(status) + (status === verification ? '' : verificationPill(verification));
/** Honest three-witness breakdown: never claims a 3-witness verified badge unless checks are actually implemented and passed. */
export function witnessSummaryPanel(summary) {
  if (!summary) return '';
  const evLabel = summary.repairEvidence === 'submitted_unverified'
    ? 'Submitted repair evidence (forensic checks pending)'
    : 'No repair evidence submitted';
  const citizenMap = {
    confirmed: 'Complainant confirmation received',
    disputed: 'Closure disputed by complainant',
    unconfirmed: 'Unconfirmed (no citizen response — silence is not confirmation)',
    pending: 'Awaiting complainant response'
  };
  const evTone = summary.repairEvidence === 'submitted_unverified' ? 'navy' : 'neutral';
  const citizenTone = summary.citizenConfirmation === 'confirmed' ? 'green'
    : summary.citizenConfirmation === 'disputed' ? 'red'
    : summary.citizenConfirmation === 'unconfirmed' ? 'coral' : 'neutral';
  return `<section class="panel mt" aria-label="Verification checks">
    ${panelHead('Verification status', pill(`Level ${Number(summary.verificationLevel) || 1}`, 'navy'), 'Honest witness checks')}
    <ul class="witness-list">
      ${witness('camera', 'Evidence witness', pill(evLabel, evTone, summary.repairEvidence === 'submitted_unverified' ? 'camera' : 'clock'), evTone)}
      ${witness('user', 'Citizen witness', pill(citizenMap[summary.citizenConfirmation] || citizenMap.pending, citizenTone, summary.citizenConfirmation === 'confirmed' ? 'check' : summary.citizenConfirmation === 'disputed' ? 'alert' : 'clock'), citizenTone)}
      ${witness('users', 'Neighbourhood witness', pill('Pending / not implemented', 'neutral', 'clock'), 'neutral')}
    </ul>
    <p class="micro mt">${summary.threeWitnessVerified ? 'All required witnesses verified for this level.' : 'Not three-witness verified. Forensic photo checks and independent neighbourhood corroboration are not implemented in this prototype.'}</p>
  </section>`;
}

/** Citizen/public-safe summary of preliminary evidence checks: NEVER displays scores, weights, GPS, or duplicate IDs. */
export function citizenIntegrityPanel(summary) {
  if (!summary) return '';
  const meta = {
    passes_preliminary_checks: ['green', 'check', 'Passes preliminary checks'],
    request_better_evidence: ['coral', 'alert', 'Request better evidence'],
    flagged_for_human_inspection: ['red', 'alert', 'Flagged for human inspection'],
    not_assessed_video: ['neutral', 'video', 'Not assessed — video evidence']
  };
  const [tone, ic, fallbackLabel] = meta[summary.outcome] || ['neutral', 'alert', summary.label || 'Preliminary checks'];
  const reasons = Array.isArray(summary.reasons) && summary.reasons.length
    ? `<ul class="mt">${summary.reasons.map(r => `<li class="micro">${esc(r)}</li>`).join('')}</ul>`
    : '';
  return `<section class="panel mt" aria-label="Preliminary evidence checks" data-integrity-outcome="${esc(summary.outcome)}">
    ${panelHead('Submitted repair evidence checks', pill(summary.label || fallbackLabel, tone, ic), 'Preliminary checks')}
    <p class="micro">${esc(summary.explanation || '')}</p>
    ${reasons}
  </section>`;
}
export function priorityPill(band) {
  const map = {High: ['coral', 'flag'], Medium: ['navy', 'flag'], Low: ['neutral', 'flag']};
  const [tone, ic] = map[band] || ['neutral', 'clock'];
  return pill(band === 'Unassessed' ? 'Not assessed' : `${band} priority`, tone, ic);
}

/** Allocation or SLA priority as bars plus the word, so urgency reads at a glance and never by colour alone. */
export function priorityLevel(value) {
  const word = String(value || '');
  const level = {low: 1, normal: 2, medium: 2, high: 3, urgent: 4, critical: 4}[word.toLowerCase()];
  if (!level) return esc(word || '—');
  return `<span class="prio prio-${level}"><span class="prio-bars" aria-hidden="true"><i></i><i></i><i></i><i></i></span>${esc(word)}</span>`;
}

export function heading({eyebrow = '', title, lead = '', actions = ''}) {
  return `<header class="page-head"><div class="page-head-text">${eyebrow ? `<p class="eyebrow">${esc(eyebrow)}</p>` : ''}<h1 tabindex="-1" id="page-title">${title}</h1>${lead ? `<p class="lead">${lead}</p>` : ''}</div>${actions ? `<div class="page-head-actions">${actions}</div>` : ''}</header>`;
}

export function notice(body, tone = 'info', iconName = 'alert', extra = '') {
  return `<div class="notice notice-${tone} ${extra}" role="note">${icon(iconName, 'notice-icon')}<div>${brandText(body)}</div></div>`;
}

export function empty(title, body = '', action = '') {
  return `<div class="empty">${icon('search', 'empty-icon')}<h3>${esc(title)}</h3>${body ? `<p>${body}</p>` : ''}${action}</div>`;
}

export function panel(inner, cls = '', attrs = '') {
  return `<section class="panel ${cls}" ${attrs}>${inner}</section>`;
}
export function panelHead(title, right = '', eyebrow = '') {
  return `<div class="panel-head"><div>${eyebrow ? `<p class="eyebrow">${esc(eyebrow)}</p>` : ''}<h2>${title}</h2></div>${right ? `<div class="panel-head-right">${right}</div>` : ''}</div>`;
}

export function logo(href = '#/camera') {
  return `<a class="logo" href="${href}" aria-label="${BRAND_NAME} home"><span class="logo-mark" aria-hidden="true"><img src="${LOGO_SRC}" alt="" width="34" height="34" decoding="async"></span><span class="logo-text"><strong>${BRAND_NAME}</strong><small>Resolved has to be proved</small></span></a>`;
}

/** Placeholder shown while a view waits for the server. The label is what assistive technology reads. */
export function skeleton(label = 'Loading…', cards = 0) {
  return `<div class="skeleton"><p class="micro">${label}</p>${cards ? '<div class="sk sk-card" aria-hidden="true"></div>'.repeat(cards) : '<div class="sk sk-title" aria-hidden="true"></div><div class="sk" aria-hidden="true"></div><div class="sk sk-short" aria-hidden="true"></div>'}</div>`;
}

/** Report progress: capture, then review, then receipt. `current` is 1, 2 or 3 (4 when finished). */
export function stepper(current, labels = ['Capture evidence', 'Review and submit', 'Receipt']) {
  return `<ol class="stepper" aria-label="Report progress">${labels.map((label, i) => {
    const n = i + 1;
    const cls = n < current ? 'is-done' : n === current ? 'is-current' : '';
    return `<li class="${cls}" ${n === current ? 'aria-current="step"' : ''}><span class="step-dot" aria-hidden="true">${n < current ? icon('check') : n}</span><span class="step-label">${label}${n < current ? '<span class="sr-only"> (done)</span>' : ''}</span></li>`;
  }).join('')}</ol>`;
}

export function demoBadge() {
  return `<span class="demo-badge" title="Browser-local prototype. Data stays on this device."><span class="dot" aria-hidden="true"></span>Local demo</span>`;
}

export function backButton(fallback = 'home') {
  return `<button type="button" class="btn btn-ghost btn-back" data-action="back" data-fallback="${fallback}" aria-label="Back to previous screen">${icon('back')}<span>Back</span></button>`;
}

export function toast(message, tone = 'info') {
  const el = document.querySelector('#toast');
  if (!el) return;
  el.dataset.tone = tone;
  el.textContent = brandText(message);
  el.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove('show'), 4500);
}

/** Accessible modal built on <dialog>. Escape and the close button are both wired. */
export function openDialog({title, body, actions = '', size = 'md', onClose} = {}) {
  const dialog = document.createElement('dialog');
  dialog.className = `dialog dialog-${size}`;
  dialog.setAttribute('aria-labelledby', 'dialog-title');
  dialog.innerHTML = `<div class="dialog-body"><div class="dialog-head"><h2 id="dialog-title">${title}</h2><button type="button" class="btn btn-ghost btn-icon" data-dialog-close aria-label="Close">${icon('x')}</button></div>${body}${actions ? `<div class="dialog-actions">${actions}</div>` : ''}</div>`;
  document.body.appendChild(dialog);
  const close = value => { if (dialog.open) dialog.close(value); };
  dialog.querySelectorAll('[data-dialog-close]').forEach(el => { el.onclick = () => close('cancel'); });
  dialog.addEventListener('close', () => { onClose?.(dialog.returnValue); dialog.remove(); });
  dialog.showModal();
  return {dialog, close};
}

export function confirmDialog({title, message, confirmLabel = 'Confirm'}) {
  return new Promise(resolve => {
    const {dialog, close} = openDialog({
      title, size: 'sm',
      body: `<p class="dialog-message">${esc(message)}</p>`,
      actions: `${btn('Cancel', 'data-dialog-cancel', 'secondary')}${btn(esc(confirmLabel), 'data-dialog-ok', 'primary')}`,
      onClose: value => resolve(value === 'ok')
    });
    dialog.querySelector('[data-dialog-cancel]').onclick = () => close('cancel');
    dialog.querySelector('[data-dialog-ok]').onclick = () => close('ok');
  });
}

const PUBLIC_LINKS = [['home', 'home', 'Home'], ['track', 'search', 'Track'], ['camera', 'plus', 'Report'], ['wards', 'layers', 'Wards'], ['login', 'user', 'Sign in']];
const PUBLIC_HREF = {login: 'login/resident'};

export function publicTopbar({back = true, fallback = 'home', right = ''} = {}) {
  const here = currentPath().split('/')[0];
  const wide = (key, iconName, label) => `<a class="btn btn-ghost nav-wide" href="#/${PUBLIC_HREF[key] || key}" ${here === key ? 'aria-current="page"' : ''}>${icon(iconName)}<span>${label}</span></a>`;
  const links = `${wide('track', 'search', 'Track')}${wide('wards', 'layers', 'Ward works')}${wide('login', 'user', 'Sign in')}<a class="btn btn-primary" href="#/camera">${icon('plus')}<span>Report issue</span></a>`;
  return `<header class="topbar"><div class="topbar-left">${back ? backButton(fallback) : ''}${logo()}</div><nav class="topbar-right" aria-label="Public navigation">${right || links}</nav></header>
    <nav class="bottom-nav" aria-label="Quick navigation">${PUBLIC_LINKS.map(([key, iconName, label]) => bottomItem('#/' + (PUBLIC_HREF[key] || key), iconName, label, here === key || (key === 'track' && here === 'verify') || (key === 'login' && here === 'register'), key === 'camera')).join('')}</nav>`;
}

function bottomItem(href, iconName, label, active, report = false) {
  return `<a class="${report ? 'nav-report ' : ''}${active ? 'active' : ''}" href="${href}" ${active ? 'aria-current="page"' : ''}>${icon(iconName)}<span>${label}</span></a>`;
}

/** Closing strip on public pages: what the service promises, and where to check it. */
export function publicFooter() {
  return `<footer class="site-foot"><p><strong>${BRAND_NAME}</strong> · Every “Resolved” claim has to be proved, can be challenged, and stays publicly verifiable.</p>
    <nav aria-label="Footer"><a href="#/track">Track a report</a><a href="#/wards">Ward works</a><a href="#/login/official">Staff sign-in</a></nav></footer>`;
}

/** Sidebar item. aria-current marks the active destination for screen readers. */
function navItem(href, iconName, label, active) {
  const path = href.replace(/^#\//, '');
  const current = currentPath();
  const isActive = current === path || (path.includes('/') && path !== 'official' && path !== 'resident' && current.startsWith(path + '/'));
  return `<a class="nav-item ${isActive ? 'active' : ''}" href="${href}" ${isActive ? 'aria-current="page"' : ''}>${icon(iconName)}<span>${label}</span></a>`;
}

export function workspaceShell({title, body}) {
  const v = viewer();
  const official = v.role === 'official';
  const staffRole = staffSession.get()?.staff?.role;
  const isSupervisorOrAdmin = ['supervisor', 'admin'].includes(staffRole);
  const base = official ? '#/official' : '#/resident';
  const items = official
    ? [[base, 'dashboard', 'Overview'], [base + '/complaints', 'list', 'Incident management'], [base + '/map', 'pin', 'City map'],
       [base + '/workorders', 'wrench', 'Work orders'], [base + '/video-review', 'video', 'Video review'], [base + '/intelligence', 'scale', 'Intelligence studio'],
       // Supervisors and admins on a server session; the API enforces the role on every request.
       ...(isSupervisorOrAdmin ? [[base + '/supervisor', 'layers', 'Supervisor wards']] : [])]
    : [[base, 'dashboard', 'Overview'], [base + '/complaints', 'list', 'My complaints'], [base + '/community', 'message', 'Community issues'],
       [base + '/map', 'pin', 'City map'], [base + '/claim', 'lock', 'Claim a complaint'], [base + '/notifications', 'bell', 'Notifications']];
  const initials = (v.name || (official ? 'Civic official' : 'Resident')).split(/\s+/).map(s => s[0]).join('').slice(0, 2).toUpperCase();
  const roleLabel = staffRole === 'supervisor' ? 'Supervisor operations' : staffRole === 'admin' ? 'City operations · Admin' : official ? 'City operations' : 'Your neighbourhood';
  const workspaceTitle = staffRole === 'supervisor' ? 'Supervisor workspace' : official ? 'Admin workspace' : 'User workspace';
  const quick = official
    ? [[base, 'dashboard', 'Overview'], [base + '/complaints', 'list', 'Cases'], isSupervisorOrAdmin ? [base + '/supervisor', 'layers', 'Wards'] : [base + '/workorders', 'wrench', 'Orders'], [base + '/map', 'pin', 'Map']]
    : [[base, 'dashboard', 'Overview'], [base + '/complaints', 'list', 'Complaints'], ['#/camera', 'plus', 'Report'], [base + '/map', 'pin', 'Map']];
  const isHere = href => { const p = href.slice(2); return currentPath() === p || (p.includes('/') && currentPath().startsWith(p + '/')); };
  return `<div class="app-shell" id="workspace">
    <a class="skip-link" href="#main">Skip to content</a>
    <aside class="sidebar" id="sidebar" aria-label="Workspace navigation">
      <div class="sidebar-head">${logo(base)}<button type="button" class="btn btn-ghost btn-icon sidebar-close" data-action="close-menu" aria-label="Close navigation">${icon('x')}</button></div>
      <p class="sidebar-role">${roleLabel}</p>
      <nav class="nav-group" aria-label="Main">${items.map(([h, i, l]) => navItem(h, i, l, currentPath())).join('')}</nav>
      <div class="nav-group nav-foot">
        ${navItem(base + '/settings', 'settings', 'Preferences', currentPath())}
        <a class="nav-item" href="#/home">${icon('home')}<span>Public entry</span></a>
      </div>
      <div class="sidebar-foot">
        <p class="sidebar-note">${state.session?.server && state.session?.role === 'resident' ? 'Resident account. Your complaints come from the ProofLoop server, which checks every request against your resident session.' : state.session?.server ? (staffRole === 'supervisor' ? 'Supervisor workspace. Complaints come from the ProofLoop server, which checks role and geographic scope.' : 'Server workspace. Complaints come from the ProofLoop server, which checks every request against your staff session.') : 'Local prototype. Records stay in this browser. Access rules are demonstration guards.'}</p>
        <button type="button" class="btn btn-ghost btn-block" data-action="logout">${icon('logout')}<span>Sign out</span></button>
      </div>
    </aside>
    <div class="sidebar-scrim" data-action="close-menu" aria-hidden="true"></div>
    <div class="workspace-main">
      <header class="workspace-bar">
        <div class="workspace-bar-left">
          <button type="button" class="btn btn-ghost btn-icon menu-toggle" data-action="open-menu" aria-controls="sidebar" aria-expanded="false" aria-label="Open navigation">${icon('menu')}</button>
          ${backButton(official ? 'official' : 'resident')}
          <p class="breadcrumb"><span>${workspaceTitle}</span><span aria-hidden="true">/</span><span class="breadcrumb-current">${esc(title)}</span></p>
        </div>
        <div class="workspace-bar-right">
          ${official ? '' : `<a class="btn btn-primary btn-sm nav-wide" href="#/camera">${icon('plus')}<span>Report issue</span></a>`}
          <a class="icon-link" href="${base}/notifications" aria-label="Notifications">${icon('bell')}</a>
          <span class="avatar" title="${esc(v.name || '')}" aria-hidden="true">${esc(initials)}</span>
        </div>
      </header>
      <main id="main" class="content" tabindex="-1">${body}</main>
    </div>
    <nav class="bottom-nav" aria-label="Quick navigation">${quick.map(([h, i, l]) => bottomItem(h, i, l, isHere(h), h === '#/camera')).join('')}<button type="button" data-action="open-menu" aria-controls="sidebar">${icon('menu')}<span>Menu</span></button></nav>
  </div>`;
}

export function currentViewerLabel() {
  const v = viewer();
  return v.role === 'official' ? 'Admin' : v.role === 'resident' ? 'Resident' : 'Public';
}

export function mapCredit() {
  return 'Map data © OpenStreetMap contributors · vector tiles by OpenFreeMap';
}

export function openLightbox(src, alt) {
  openDialog({
    title: 'Enlarged evidence', size: 'lg',
    body: `<figure class="lightbox"><img src="${esc(src)}" alt="${esc(alt)}"></figure>`
  });
}

export {navigate, state};
