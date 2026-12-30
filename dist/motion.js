// Presentation enhancements that run after a view has rendered: page entrance, sliding navigation
// indicators, number count-up and phone-friendly tables. Nothing here fetches data, changes a value or
// handles a business action, and every effect is skipped when the visitor prefers reduced motion.

const reduced = () => !!globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const EASE = 'cubic-bezier(.22,.8,.32,1)';
const lastSpot = new Map();
let sidebarScroll = 0;
let enterTimer = 0;
let loadingTimer = 0;

/** Slides the highlight of an active item (its ::before) from where the previous highlight was. */
function slide(el, from, to) {
  if (reduced() || !from || typeof el.animate !== 'function') return;
  const x = from.x - to.x;
  const y = from.y - to.y;
  if (!x && !y) return;
  try {
    el.animate([{transform: `translate(${x}px, ${y}px)`}, {transform: 'none'}], {duration: 340, easing: EASE, pseudoElement: '::before'});
  } catch { /* the highlight simply appears in place */ }
}

function glide(key, el) {
  if (!el || !el.offsetParent) return;
  const to = {x: el.offsetLeft, y: el.offsetTop};
  slide(el, lastSpot.get(key), to);
  lastSpot.set(key, to);
}

/** Counts a KPI up to the number the view already printed. The printed text is always restored. */
function countUp(el) {
  const text = el.textContent;
  const target = Number(text);
  if (!/^\d+$/.test(text) || target < 2) return;
  const start = performance.now();
  const length = 650;
  const finish = () => { el.textContent = text; };
  const step = now => {
    if (!el.isConnected) return;
    const p = Math.min(1, (now - start) / length);
    if (p >= 1) return finish();
    el.textContent = String(Math.round(target * (1 - (1 - p) ** 3)));
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
  setTimeout(finish, length + 250);  // background tabs do not run animation frames
}

/** Copies each column heading onto its cells so a dense table can be shown as cards on a phone. */
function labelTables(root) {
  root.querySelectorAll('table.data-table').forEach(table => {
    const rows = table.querySelectorAll('tbody tr:not([data-labelled])');
    if (!rows.length) return;
    const heads = [...table.querySelectorAll('thead th')].map(th => th.textContent.trim());
    if (!heads.length) return;
    // CSS display changes drop native table semantics in some browsers, so they are stated explicitly.
    if (!table.dataset.cards) {
      table.dataset.cards = '';
      table.setAttribute('role', 'table');
      table.querySelectorAll('thead, tbody').forEach(g => g.setAttribute('role', 'rowgroup'));
      table.querySelectorAll('thead tr').forEach(r => r.setAttribute('role', 'row'));
      table.querySelectorAll('thead th').forEach(h => h.setAttribute('role', 'columnheader'));
    }
    rows.forEach(row => {
      row.dataset.labelled = '';
      row.setAttribute('role', 'row');
      [...row.cells].forEach((cell, i) => {
        cell.setAttribute('role', cell.tagName === 'TH' ? 'rowheader' : 'cell');
        if (heads[i]) {
          cell.dataset.label = heads[i];
          if (heads[i].length > 11) cell.dataset.labelLines = heads[i].length > 21 ? '3' : '2';
        }
      });
    });
  });
}

export function beforeRoute(app, entering) {
  sidebarScroll = document.querySelector('.sidebar')?.scrollTop || 0;
  clearTimeout(loadingTimer);
  loadingTimer = setTimeout(() => document.documentElement.classList.add('route-loading'), 160);
  clearTimeout(enterTimer);
  app.classList.toggle('is-entering', entering && !reduced());
}

export function afterRoute(app, entering) {
  clearTimeout(loadingTimer);
  document.documentElement.classList.remove('route-loading');
  const sidebar = document.querySelector('.sidebar');
  if (sidebar) sidebar.scrollTop = sidebarScroll;
  glide('sidebar', document.querySelector('.sidebar .nav-item.active'));
  glide('bottom', document.querySelector('.bottom-nav .active'));
  if (entering && !reduced() && !document.hidden) app.querySelectorAll('.stat-value').forEach(countUp);
  clearTimeout(enterTimer);
  enterTimer = setTimeout(() => app.classList.remove('is-entering'), 1000);
}

export function startMotion(app) {
  if (typeof MutationObserver === 'function') {
    new MutationObserver(() => labelTables(app)).observe(app, {childList: true, subtree: true});
  }
  // Filter tabs: the highlight travels from the old tab to the new one after the view has switched.
  document.addEventListener('click', e => {
    const tab = e.target.closest?.('[role=tab]');
    const old = tab?.closest('[role=tablist]')?.querySelector('[aria-selected="true"]');
    if (!old || old === tab) return;
    const from = {x: old.offsetLeft, y: old.offsetTop};
    const id = tab.id;
    requestAnimationFrame(() => {
      const now = (id && document.getElementById(id)) || tab;
      if (now.isConnected && now.getAttribute('aria-selected') === 'true') slide(now, from, {x: now.offsetLeft, y: now.offsetTop});
    });
  }, true);
}
