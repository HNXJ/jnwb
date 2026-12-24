/*
  jnwb dashboard renderer. Fills index.html from data.json, which the dashboard build writes.
  Modern ES2020 in one function scope: no build step, no framework.
*/
(() => {
  'use strict';

  const DATA_URL = 'data.json';
  const THEME_KEY = 'jnwb-dashboard-theme';
  const THEMES = ['system', 'light', 'dark'];
  const NOT_RECORDED = 'Not recorded';
  const NONE_RECORDED = 'None recorded.';
  const MIDDOT = '·';
  const EN_DASH = '–';
  const UP = '▲';
  const DOWN = '▼';

  const systemDark = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  let theme = 'system';
  let tabs = [];
  const charts = [];
  let figureImages = [];

  // ---- values & derived slots ---------------------------------------------

  const isMissing = (v) => v === null || v === undefined;
  const isBlank = (v) => isMissing(v) || v === '';
  const field = (key) => (row) => row[key];

  function lookup(data, path) {
    let node = data;
    for (const key of path.split('.')) {
      if (isMissing(node) || typeof node !== 'object') return undefined;
      node = node[key];
    }
    return isMissing(node) ? undefined : node;
  }

  function derivePythonRange(data) {
    const classifiers = lookup(data, 'release.python');
    if (!Array.isArray(classifiers)) return undefined;
    const versions = [];
    for (const c of classifiers) {
      const m = /\d+\.\d+/.exec(String(c));
      if (m && !versions.includes(m[0])) versions.push(m[0]);
    }
    if (!versions.length) return undefined;
    const first = versions[0];
    const last = versions[versions.length - 1];
    return first === last ? first : first + EN_DASH + last;
  }

  const DERIVED = {
    'overview.python_range': derivePythonRange,
    'overview.verified_count': (d) => {
      const f = lookup(d, 'verified.functions');
      return Array.isArray(f) ? f.length : undefined;
    },
    'overview.ci_count': (d) => {
      const l = lookup(d, 'ci.legs');
      return Array.isArray(l) ? l.length : undefined;
    },
    'overview.suite_summary': (d) => {
      const s = lookup(d, 'suite');
      return s && typeof s.passed === 'number' ? `${s.passed} passed` : undefined;
    },
    'overview.suite_sub': (d) => {
      const s = lookup(d, 'suite');
      if (!s || typeof s.passed !== 'number') return 'full suite receipt';
      return `${s.failed} failed, ${s.skipped} skipped, ${s.xfailed} xfailed (${s.duration_s}s)`;
    },
    'overview.suite_coverage': (d) => {
      const s = lookup(d, 'suite');
      if (!s) return undefined;
      return isMissing(s.coverage) ? 'Not measured' : `${s.coverage}%`;
    }
  };

  function valueAt(data, path) {
    return Object.prototype.hasOwnProperty.call(DERIVED, path) ? DERIVED[path](data) : lookup(data, path);
  }

  function isSafeUrl(url) {
    const compact = String(url).replace(/[\u0000- \u007f]/g, '');
    const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(compact);
    return !scheme || /^https?$/i.test(scheme[1]);
  }

  function docsBase(data) {
    const docs = lookup(data, 'release.links.docs');
    if (isBlank(docs) || !isSafeUrl(docs)) return null;
    return /\/$/.test(docs) ? docs : `${docs}/`;
  }

  function apiUrl(docs, module) {
    const anchor = module ? `#module-${encodeURIComponent(String(module).replace(/\./g, '').toLowerCase())}` : '';
    return `${docs}api/${anchor}`;
  }

  function symbolModules(data) {
    const modules = Object.create(null);
    const groups = lookup(data, 'api.groups');
    for (const group of Array.isArray(groups) ? groups : []) {
      for (const sym of Array.isArray(group.symbols) ? group.symbols : []) {
        modules[sym] = group.module;
      }
    }
    return modules;
  }

  // ---- DOM helpers --------------------------------------------------------

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    if (attrs && typeof attrs === 'string') {
      node.className = attrs;
    } else if (attrs && typeof attrs === 'object') {
      for (const [k, v] of Object.entries(attrs)) {
        if (isMissing(v) || v === false) continue;
        if (k === 'className' || k === 'class') node.className = v;
        else if (k === 'textContent') node.textContent = v;
        else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v);
        else node.setAttribute(k, v === true ? '' : String(v));
      }
    }
    const append = (c) => {
      if (isMissing(c) || c === false) return;
      if (Array.isArray(c)) c.forEach(append);
      else node.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
    };
    children.forEach(append);
    return node;
  }

  const emptyNote = (text) => el('p', 'empty', text || NONE_RECORDED);

  function setEmpty(container, text) {
    container.replaceChildren(emptyNote(text || NOT_RECORDED));
  }

  function setText(node, value) {
    if (isBlank(value)) {
      node.textContent = NOT_RECORDED;
      node.classList.add('empty');
    } else {
      node.textContent = String(value);
      node.classList.remove('empty');
    }
  }

  function setHref(node, value) {
    if (isBlank(value) || !isSafeUrl(value)) {
      node.removeAttribute('href');
      node.classList.add('empty');
      return false;
    }
    node.setAttribute('href', value);
    node.classList.remove('empty');
    return true;
  }

  function fillSlots(data) {
    document.querySelectorAll('[data-slot]').forEach((n) => setText(n, valueAt(data, n.getAttribute('data-slot'))));
    document.querySelectorAll('[data-slot-href]').forEach((n) => setHref(n, valueAt(data, n.getAttribute('data-slot-href'))));
  }

  // ---- Markdown-lite ------------------------------------------------------

  const escapeHtml = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  function formatPlain(escaped) {
    return escaped
      .replace(/\[([^\]]+)\]\(([^()\s]+)\)/g, (whole, label, url) =>
        isSafeUrl(url) ? `<a href="${url}">${label}</a>` : whole)
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/\*([^*]+)\*/g, '<em>$1</em>');
  }

  function markdownLite(text) {
    return String(text).split(/`([^`]+)`/).map((part, i) =>
      i % 2 ? `<code>${escapeHtml(part)}</code>` : formatPlain(escapeHtml(part))
    ).join('');
  }

  function markdownCell(text) {
    const span = el('span');
    span.innerHTML = markdownLite(text);
    return span;
  }

  // ---- theme --------------------------------------------------------------

  function storedTheme() {
    try {
      const saved = window.localStorage.getItem(THEME_KEY);
      return THEMES.includes(saved) ? saved : 'system';
    } catch { return 'system'; }
  }

  function storeTheme(choice) {
    try { window.localStorage.setItem(THEME_KEY, choice); } catch { /* ignore */ }
  }

  function tokens() {
    const cs = getComputedStyle(document.documentElement);
    const get = (k) => cs.getPropertyValue(k).trim();
    return {
      bg: get('--bg'), surface: get('--surface'), border: get('--border'),
      text: get('--text'), muted: get('--muted'), accent: get('--accent'),
      accent2: get('--accent-2'), ok: get('--ok'), warn: get('--warn'),
      categorical: [1, 2, 3, 4, 5, 6].map((i) => get(`--cat-${i}`))
    };
  }

  function applyTheme(choice) {
    theme = choice;
    const root = document.documentElement;
    if (choice === 'system') root.removeAttribute('data-theme');
    else root.setAttribute('data-theme', choice);
    const effective = choice === 'system' ? (systemDark && systemDark.matches ? 'dark' : 'light') : choice;
    const btn = document.getElementById('theme-toggle');
    if (btn) {
      btn.textContent = effective === 'dark' ? '☀' : '◐';
      btn.title = `Theme: ${choice} (click to cycle)`;
    }
    figureImages.forEach((img) => { img.src = effective === 'dark' ? img.dataset.dark : img.dataset.light; });
    charts.forEach((draw) => draw(tokens()));
  }

  function setupTheme() {
    document.getElementById('theme-toggle').addEventListener('click', () => {
      const next = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
      storeTheme(next);
      applyTheme(next);
    });
    if (systemDark) {
      const onChange = () => { if (theme === 'system') applyTheme('system'); };
      if (systemDark.addEventListener) systemDark.addEventListener('change', onChange);
      else if (systemDark.addListener) systemDark.addListener(onChange);
    }
    applyTheme(storedTheme());
  }

  // ---- tabs & hash routing ------------------------------------------------

  const hashName = () => {
    const h = window.location.hash.replace(/^#/, '');
    if (h.startsWith('validation/')) return 'validation';
    if (h === 'openscope-glo') return 'validation';
    if (h === 'roadmap') return 'releases';
    return h;
  };

  function selectTab(name, moveFocus) {
    const names = tabs.map((t) => t.getAttribute('aria-controls'));
    const chosen = names.includes(name) ? name : names[0];
    tabs.forEach((t) => {
      const on = t.getAttribute('aria-controls') === chosen;
      t.setAttribute('aria-selected', on ? 'true' : 'false');
      t.tabIndex = on ? 0 : -1;
      if (on && moveFocus) t.focus();
    });
    names.forEach((p) => {
      const panel = document.getElementById(p);
      if (panel) panel.hidden = p !== chosen;
    });
    const h = window.location.hash.replace(/^#/, '');
    if (h === 'openscope-glo' || h === 'roadmap') {
      const target = document.getElementById(h === 'roadmap' ? 'roadmap-table' : 'openscope-glo');
      if (target && typeof target.scrollIntoView === 'function') target.scrollIntoView();
    }
    if (window.Plotly) {
      document.querySelectorAll(`#${chosen} .js-plotly-plot`).forEach((p) => window.Plotly.Plots.resize(p));
    }
  }

  function activate(name, moveFocus) {
    selectTab(name, moveFocus);
    try { history.replaceState(null, '', `#${name}`); } catch { /* ignore */ }
  }

  function setupTabs() {
    tabs = Array.from(document.querySelectorAll('nav.tabs button[role="tab"]'));
    tabs.forEach((tab) => {
      tab.addEventListener('click', () => activate(tab.getAttribute('aria-controls'), false));
      tab.addEventListener('keydown', (e) => {
        const i = tabs.indexOf(tab);
        let next = i;
        if (e.key === 'ArrowRight') next = (i + 1) % tabs.length;
        else if (e.key === 'ArrowLeft') next = (i - 1 + tabs.length) % tabs.length;
        else if (e.key === 'Home') next = 0;
        else if (e.key === 'End') next = tabs.length - 1;
        else return;
        e.preventDefault();
        activate(tabs[next].getAttribute('aria-controls'), true);
      });
    });
    selectTab(hashName(), false);
  }

  function setupCards() {
    document.querySelectorAll('[data-target]').forEach((card) => {
      card.tabIndex = 0;
      card.setAttribute('role', 'button');
      const go = () => activate(card.getAttribute('data-target'), false);
      card.addEventListener('click', go);
      card.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); }
      });
    });
  }

  // ---- sortable, filtered tables -----------------------------------------

  function makeTable(table, search, columns, rows, matches) {
    if (!rows || !rows.length) {
      table.replaceChildren(el('caption', 'empty', NOT_RECORDED));
      if (search) search.disabled = true;
      return;
    }
    let sortIndex = -1;
    let sortAsc = true;
    const choose = (i) => {
      sortAsc = sortIndex === i ? !sortAsc : true;
      sortIndex = i;
      paint();
    };
    function paint() {
      const q = search ? search.value.trim().toLowerCase() : '';
      let shown = q && matches ? rows.filter((r) => matches(r, q)) : rows;
      if (sortIndex >= 0) {
        const col = columns[sortIndex];
        const key = col.sort;
        shown = shown.slice().sort((a, b) => {
          const av = key(a);
          const bv = key(b);
          const cmp = col.numeric ? (Number(av) || 0) - (Number(bv) || 0)
            : String(av ?? '').localeCompare(String(bv ?? ''));
          return sortAsc ? cmp : -cmp;
        });
      }
      const thead = el('thead', null, el('tr', null, columns.map((col, i) => {
        const cls = col.numeric ? 'num' : '';
        const arrow = sortIndex === i ? ` ${sortAsc ? UP : DOWN}` : '';
        const th = el('th', { className: cls, tabIndex: 0 }, `${col.label}${arrow}`);
        if (sortIndex === i) th.setAttribute('aria-sort', sortAsc ? 'ascending' : 'descending');
        th.addEventListener('click', () => choose(i));
        th.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(i); }
        });
        return th;
      })));
      const tbody = el('tbody', null, shown.length
        ? shown.map((r) => el('tr', null, columns.map((col) => {
            const val = col.cell(r);
            return el('td', col.numeric ? 'num' : '', val instanceof Node ? val : (isBlank(val) ? '' : String(val)));
          })))
        : el('tr', null, el('td', { colSpan: columns.length, className: 'empty' }, 'No matching rows.')));
      table.replaceChildren(thead, tbody);
    }
    if (search) search.addEventListener('input', paint);
    paint();
  }

  // ---- releases, CI, roadmap ----------------------------------------------

  function renderReleases(data) {
    const releases = lookup(data, 'releases');
    const select = document.getElementById('release-select');
    const kindSelect = document.getElementById('release-kind');
    const search = document.getElementById('release-search');
    const box = document.getElementById('release-entries');
    if (!Array.isArray(releases) || !releases.length) {
      select.disabled = kindSelect.disabled = search.disabled = true;
      setEmpty(box);
      return;
    }
    const kinds = [];
    for (const r of releases) {
      for (const e of (Array.isArray(r.entries) ? r.entries : [])) {
        if (!kinds.includes(e.kind)) kinds.push(e.kind);
      }
    }
    kindSelect.replaceChildren(el('option', { value: '' }, 'All kinds'), ...kinds.map((k) => el('option', { value: k }, k)));
    select.replaceChildren(
      ...releases.map((r, i) => el('option', { value: i }, `${r.version} (${r.date})${r.archived ? ' [archived]' : ''}`)),
      el('option', { value: 'all' }, 'All releases')
    );

    function paint() {
      const v = select.value;
      const chosen = v === 'all' ? releases : [releases[Number(v)] || releases[0]];
      const kind = kindSelect.value;
      const q = search.value.trim().toLowerCase();
      const rows = [];
      for (const r of chosen) {
        for (const e of (Array.isArray(r.entries) ? r.entries : [])) {
          if ((!kind || e.kind === kind) && (!q || e.text.toLowerCase().includes(q) || e.kind.toLowerCase().includes(q))) {
            rows.push({ version: r.version, kind: e.kind, text: e.text });
          }
        }
      }
      if (!rows.length) {
        box.replaceChildren(emptyNote('No matching entries.'));
        return;
      }
      box.replaceChildren(el('ul', null, rows.map((e) => {
        const li = el('li', null, el('span', 'tag', e.kind), ' ');
        if (v === 'all') li.appendChild(el('code', null, `${e.version} `));
        li.appendChild(markdownCell(e.text));
        return li;
      })));
    }
    select.addEventListener('change', paint);
    kindSelect.addEventListener('change', paint);
    search.addEventListener('input', paint);
    paint();
  }

  function renderCi(data) {
    const legs = lookup(data, 'ci.legs');
    const table = document.getElementById('ci-table');
    if (!Array.isArray(legs) || !legs.length) {
      table.replaceChildren(el('caption', 'empty', NOT_RECORDED));
      return;
    }
    makeTable(table, null, [
      { label: 'Python', sort: field('python'), cell: (l) => el('code', null, l.python || '') },
      { label: 'OS', sort: field('os'), cell: field('os') },
      { label: 'Note', sort: field('note'), cell: (l) => l.note || '' }
    ], legs);
  }

  function renderRoadmap(data) {
    const rows = lookup(data, 'roadmap');
    const box = document.getElementById('roadmap-table');
    if (!Array.isArray(rows) || !rows.length) {
      box.replaceChildren(emptyNote('No planned releases recorded.'));
      return;
    }
    const listCell = (vals) => !Array.isArray(vals) || !vals.length
      ? el('span', 'empty', '—')
      : el('ul', null, vals.map((v) => el('li', null, String(v))));
    const table = el('table');
    makeTable(table, null, [
      { label: 'Release', sort: field('version'), cell: (r) => el('code', null, r.version) },
      { label: 'Status', sort: field('status'), cell: (r) => el('span', 'tag', r.status) },
      { label: 'Theme', sort: field('theme'), cell: field('theme') },
      { label: 'Goal', sort: field('goal'), cell: field('goal') },
      { label: 'Scope', sort: (r) => (r.scope || []).join(' '), cell: (r) => listCell(r.scope) },
      { label: 'Needs', sort: (r) => (r.needs || []).join(' '), cell: (r) => listCell(r.needs) }
    ], rows);
    box.replaceChildren(table);
  }

  // ---- validation proof & references --------------------------------------

  function renderVerified(data) {
    const functions = lookup(data, 'verified.functions');
    const openState = Object.create(null);
    const cols = [
      { label: 'Function', sort: field('qualname'), cell: (r) => el('code', null, r.qualname) },
      { label: 'File', sort: field('file'), cell: (r) => el('code', null, r.file) },
      { label: 'Verified at', sort: field('verified_at'), cell: (r) => el('code', null, r.verified_at) },
      {
        label: 'Tests',
        sort: (r) => (Array.isArray(r.tests) ? r.tests.length : 0),
        cell: (r) => {
          const names = Array.isArray(r.tests) ? r.tests : [];
          if (!names.length) return '';
          const key = `${r.file}::${r.qualname}`;
          const details = el('details', { open: Boolean(openState[key]) },
            el('summary', null, `${names.length} ${names.length === 1 ? 'test' : 'tests'}`),
            el('ul', null, names.map((n) => el('li', null, el('code', null, n))))
          );
          details.addEventListener('toggle', () => { openState[key] = details.open; });
          return details;
        }
      }
    ];
    makeTable(
      document.getElementById('verified-table'),
      document.getElementById('verified-search'),
      cols,
      Array.isArray(functions) ? functions : null,
      (r, q) => `${r.qualname} ${r.file} ${(r.tests || []).join(' ')}`.toLowerCase().includes(q)
    );
  }

  function renderValidations(data) {
    const cards = lookup(data, 'validations');
    const cols = [
      {
        label: 'Section',
        sort: field('section'),
        cell: (c) => el('div', null, el('span', 'tag', c.section), el('br'), el('span', 'muted', c.evidence_class || ''))
      },
      {
        label: 'Receipt',
        sort: field('title'),
        cell: (c) => {
          const box = el('div', null, markdownCell(c.title));
          if (c.html) box.append(' ', el('a', { href: c.html }, 'HTML report'));
          return box;
        }
      },
      {
        label: 'Recorded',
        sort: (c) => JSON.stringify(c.fields || {}),
        cell: (c) => {
          const entries = Object.entries(c.fields || {});
          if (!entries.length) return el('span', 'empty', NOT_RECORDED);
          const list = el('div');
          entries.forEach(([k, v], i) => {
            if (i) list.appendChild(el('br'));
            list.append(el('span', 'muted', `${k}: `), Array.isArray(v) ? v.join(', ') : markdownCell(String(v)));
          });
          return list;
        }
      },
      {
        label: 'Provenance',
        sort: field('path'),
        cell: (c) => {
          const box = el('div', null, el('code', null, c.path), el('br'), el('code', null, c.commit.slice(0, 7)));
          if (c.recorded_commit && c.recorded_commit !== c.commit) {
            box.append(' (states ', el('code', null, c.recorded_commit.slice(0, 7)), ')');
          }
          box.append(' · ', el('code', null, `${c.sha256.slice(0, 12)}…`));
          return box;
        }
      }
    ];
    makeTable(
      document.getElementById('validation-table'),
      document.getElementById('validation-search'),
      cols,
      Array.isArray(cards) ? cards : null,
      (c, q) => `${c.section} ${c.evidence_class || ''} ${c.title} ${c.path} ${c.commit} ${JSON.stringify(c.fields || {})}`.toLowerCase().includes(q)
    );
  }

  function renderReferences(data) {
    const refs = lookup(data, 'references');
    const box = document.getElementById('references');
    if (!Array.isArray(refs) || !refs.length) { setEmpty(box); return; }
    box.replaceChildren(el('ul', null, refs.map((r) => {
      if (r.url && isSafeUrl(r.url)) return el('li', null, el('a', { href: r.url }, r.text));
      return el('li', null, r.text);
    })));
  }

  // ---- charts -------------------------------------------------------------

  function addChart(box, draw) {
    if (!window.Plotly) {
      box.replaceChildren(el('p', 'empty', 'Chart unavailable (Plotly did not load).'));
      return;
    }
    const render = (colors) => {
      const spec = draw(colors);
      if (spec) window.Plotly.react(box, spec.data, spec.layout, { responsive: true, displayModeBar: false });
    };
    charts.push(render);
    render(tokens());
  }

  const baseLayout = (c, extra) => ({
    paper_bgcolor: c.surface, plot_bgcolor: c.surface,
    font: { color: c.text, size: 12 },
    margin: { t: 36, r: 16, b: 48, l: 56 },
    ...extra
  });

  function renderReleaseCounts(releases) {
    const box = document.getElementById('chart-release-counts');
    if (!Array.isArray(releases) || !releases.length) { setEmpty(box); return; }
    const oldestFirst = releases.slice().reverse();
    const named = ['Added', 'Changed', 'Deprecated', 'Removed', 'Fixed', 'Breaking'];
    const count = (r, group) => r.counts_by_kind[group];
    const groups = [...named, 'Other'].filter((g) => oldestFirst.some((r) => count(r, g) > 0));
    document.getElementById('release-counts-table').replaceChildren(
      el('thead', null, el('tr', null, el('th', { scope: 'col' }, 'Release'), ...groups.map((g) => el('th', { scope: 'col' }, g)))),
      el('tbody', null, ...releases.map((r) => el('tr', null, el('th', { scope: 'row' }, r.version), ...groups.map((g) => el('td', null, String(count(r, g)))))))
    );
    addChart(box, (c) => {
      return {
        data: groups.map((g) => ({
          type: 'bar', name: g,
          x: oldestFirst.map((r) => r.version),
          y: oldestFirst.map((r) => count(r, g)),
          marker: { color: g === 'Other' ? c.muted : c.categorical[named.indexOf(g)] }
        })),
        layout: baseLayout(c, {
          barmode: 'stack', title: 'Changelog entries per release',
          xaxis: { title: 'Release', gridcolor: c.border },
          yaxis: { title: 'Entries', gridcolor: c.border },
          legend: { orientation: 'h', y: -0.22 }
        })
      };
    });
  }

  function renderBaseline(rows, provenance) {
    const box = document.getElementById('chart-baseline');
    const meta = document.getElementById('baseline-meta');
    if (provenance && meta) {
      const parts = [
        provenance.python_version, provenance.hardware, provenance.timing_statistic,
        provenance.platform, provenance.python ? `Python ${provenance.python}` : null,
        provenance.commit ? provenance.commit.slice(0, 8) : null, provenance.date
      ].filter(Boolean);
      meta.textContent = parts.join(` ${MIDDOT} `);
    }
    if (!Array.isArray(rows) || !rows.length) { setEmpty(box); return; }
    const sorted = rows.slice().sort((a, b) => a.time_ms - b.time_ms);
    box.style.minHeight = `${Math.max(520, sorted.length * 26)}px`;
    addChart(box, (c) => ({
      data: [{
        type: 'bar', orientation: 'h',
        y: sorted.map((r) => r.name), x: sorted.map((r) => r.time_ms),
        customdata: sorted.map((r) => [r.peak_mb, r.scale]),
        hovertemplate: '%{y}: %{x:.2f} ms (%{customdata[0]:.1f} MB, %{customdata[1]})<extra></extra>',
        marker: { color: c.accent }
      }],
      layout: baseLayout(c, {
        title: 'Baseline operation times (ms)',
        height: Math.max(520, sorted.length * 26),
        margin: { t: 40, r: 24, b: 48, l: 220 },
        xaxis: { title: 'Milliseconds', gridcolor: c.border },
        yaxis: { automargin: true }
      })
    }));
  }

  function renderPeakMemory(peak) {
    const box = document.getElementById('chart-peak-memory');
    const meta = document.getElementById('peak-memory-meta');
    if (meta && peak) {
      meta.textContent = [peak.jnwb_version ? `v${peak.jnwb_version}` : null, peak.platform,
        peak.python ? `Python ${peak.python}` : null, peak.commit ? peak.commit.slice(0, 8) : null].filter(Boolean).join(` ${MIDDOT} `);
    }
    const ops = peak && Array.isArray(peak.operations) ? peak.operations : null;
    if (!ops || !ops.length) { setEmpty(box); return; }
    const sorted = ops.slice().sort((a, b) => a.peak_mib - b.peak_mib);
    const unit = peak.unit || 'MiB';
    addChart(box, (c) => ({
      data: [
        { type: 'bar', orientation: 'h', name: `Peak (${unit})`, y: sorted.map((o) => o.name), x: sorted.map((o) => o.peak_mib), marker: { color: c.accent } },
        { type: 'bar', orientation: 'h', name: `Added (${unit})`, y: sorted.map((o) => o.name), x: sorted.map((o) => o.added_mib), marker: { color: c.accent2 } }
      ],
      layout: baseLayout(c, {
        barmode: 'group', title: `Peak memory (${unit})`,
        margin: { t: 40, r: 24, b: 48, l: 200 },
        xaxis: { title: unit, gridcolor: c.border },
        yaxis: { automargin: true },
        legend: { orientation: 'h', y: -0.18 }
      })
    }));
  }

  function renderImport(imports) {
    const box = document.getElementById('chart-import');
    const kpis = document.getElementById('import-kpis');
    if (!imports) { setEmpty(box); return; }
    if (kpis) {
      const parts = [
        !isMissing(imports.cold_ms) ? `Cold: ${imports.cold_ms} ms` : null,
        !isMissing(imports.warm_median_ms) ? `Warm median: ${imports.warm_median_ms} ms` : null,
        !isMissing(imports.warm_peak_mb) ? `Warm peak: ${imports.warm_peak_mb} MB` : null,
        !isMissing(imports.modules) ? `Modules: ${imports.modules}` : null
      ].filter(Boolean);
      kpis.textContent = parts.join(` ${MIDDOT} `);
    }
    const top = Array.isArray(imports.top_modules) ? imports.top_modules : [];
    if (!top.length) { setEmpty(box); return; }
    const sorted = top.slice().sort((a, b) => a.ms - b.ms);
    addChart(box, (c) => ({
      data: [{
        type: 'bar', orientation: 'h',
        y: sorted.map((m) => m.name), x: sorted.map((m) => m.ms),
        marker: { color: c.accent }
      }],
      layout: baseLayout(c, {
        title: 'Import time by top module (ms)',
        margin: { t: 40, r: 24, b: 48, l: 200 },
        xaxis: { title: 'Milliseconds', gridcolor: c.border },
        yaxis: { automargin: true }
      })
    }));
  }

  function renderPerformance(data) {
    const perf = lookup(data, 'performance');
    renderBaseline(perf ? perf.baseline : null, perf ? perf.baseline_provenance : null);
    renderPeakMemory(perf ? perf.peak_memory : null);
    renderImport(perf ? perf.import : null);
    const order = lookup(data, 'order');
    makeTable(
      document.getElementById('order-table'),
      document.getElementById('order-search'),
      [
        { label: 'Export', sort: field('export'), cell: (r) => el('code', null, r.export) },
        { label: 'Module', sort: field('module'), cell: (r) => r.module ? el('code', null, r.module) : '' },
        { label: 'Order', sort: field('order'), cell: (r) => el('code', null, r.order) },
        { label: 'Evidence', sort: field('evidence'), cell: (r) => r.evidence || '' }
      ],
      Array.isArray(order) ? order : null,
      (r, q) => `${r.export} ${r.module || ''} ${r.order} ${r.evidence || ''}`.toLowerCase().includes(q)
    );
  }

  // ---- API & Skills -------------------------------------------------------

  function renderApi(data) {
    const box = document.getElementById('api-groups');
    const search = document.getElementById('api-search');
    const groups = lookup(data, 'api.groups');
    const docs = docsBase(data);
    if (!Array.isArray(groups) || !groups.length) {
      search.disabled = true;
      setEmpty(box);
      return;
    }
    const built = groups.map((g) => {
      const syms = (Array.isArray(g.symbols) ? g.symbols : []).map((s) => ({
        name: s,
        node: el('li', null, docs ? el('a', { href: apiUrl(docs, g.module) }, el('code', null, s)) : el('code', null, s))
      }));
      const h3 = el('h3', null, el('code', null, g.module));
      if (g.extra) h3.append(' ', el('span', 'tag', `extra: ${g.extra}`));
      const panel = el('div', 'panel', h3, el('ul', null, syms.map((s) => s.node)));
      return { module: g.module, extra: g.extra || '', items: syms, panel };
    });
    box.replaceChildren(...built.map((g) => g.panel));
    search.addEventListener('input', () => {
      const q = search.value.trim().toLowerCase();
      for (const g of built) {
        let shown = 0;
        for (const s of g.items) {
          const hit = !q || s.name.toLowerCase().includes(q) || g.module.toLowerCase().includes(q) || g.extra.toLowerCase().includes(q);
          s.node.hidden = !hit;
          if (hit) shown += 1;
        }
        g.panel.hidden = shown === 0;
      }
    });
  }

  function renderSkills(data) {
    const items = lookup(data, 'skills.items');
    makeTable(
      document.getElementById('skills-table'),
      document.getElementById('skills-search'),
      [
        { label: 'Skill', sort: field('name'), cell: (s) => el('code', null, s.name) },
        { label: 'Description', sort: field('description'), cell: field('description') }
      ],
      Array.isArray(items) ? items : null,
      (s, q) => `${s.name} ${s.description}`.toLowerCase().includes(q)
    );
  }

  // ---- figures ------------------------------------------------------------

  function openFigure(title, img) {
    const dialog = document.getElementById('figure-dialog');
    const large = dialog.querySelector('img');
    large.src = img.src;
    large.alt = title;
    dialog.querySelector('figcaption').textContent = title;
    if (typeof dialog.showModal === 'function') dialog.showModal();
  }

  function renderFigures(data) {
    const gallery = document.getElementById('figure-gallery');
    const search = document.getElementById('figures-search');
    const topic = document.getElementById('figures-topic');
    const figures = lookup(data, 'figures');
    figureImages = [];
    if (!Array.isArray(figures) || !figures.length) { setEmpty(gallery); return; }
    const cards = figures.map((fig) => {
      const img = el('img', { alt: fig.title, loading: 'lazy', 'data-light': fig.light, 'data-dark': fig.dark });
      figureImages.push(img);
      const zoom = el('button', { type: 'button', className: 'zoom', 'aria-label': `Enlarge: ${fig.title}`, onclick: () => openFigure(fig.title, img) }, img);
      const unit = fig.n === 1 ? String(fig.n_unit).replace(/s$/, '') : fig.n_unit;
      const meta = [fig.status, isMissing(fig.n) ? null : `n = ${fig.n} ${unit}`].filter(Boolean).join(` ${MIDDOT} `);
      const links = el('p', 'links-row');
      if (fig.interactive && isSafeUrl(fig.interactive)) links.append(el('a', { href: fig.interactive }, 'interactive'));
      if (fig.docs_page && isSafeUrl(fig.docs_page)) links.append(el('a', { href: fig.docs_page }, 'docs'));
      const cap = el('figcaption', null, el('strong', null, fig.title), el('span', 'meta', meta), links);
      const words = `${fig.title} ${fig.id} ${fig.topic || ''} ${fig.status || ''}`.toLowerCase();
      return { node: el('figure', null, zoom, cap), topic: fig.topic || '', words };
    });
    gallery.replaceChildren(...cards.map((c) => c.node));
    for (const name of [...new Set(cards.map((c) => c.topic).filter(Boolean))].sort()) {
      topic.append(el('option', { value: name }, name));
    }
    const undocumented = '(none)';
    if (cards.some((c) => !c.topic)) topic.append(el('option', { value: undocumented }, 'Not in a docs page'));
    const filter = () => {
      const q = search.value.trim().toLowerCase();
      const wanted = topic.value === undocumented ? '' : topic.value;
      for (const c of cards) c.node.hidden = (!!topic.value && c.topic !== wanted) || (!!q && !c.words.includes(q));
      document.getElementById('figures-status').textContent = cards.every((c) => c.node.hidden) ? 'No figures match.' : '';
    };
    search.addEventListener('input', filter);
    topic.addEventListener('change', filter);
  }

  // ---- OpenScope GLO showcases --------------------------------------------

  const SHOWCASE_GROUPS = [
    { status: 'published', id: 'showcase-published', label: 'Published findings' },
    { status: 'exploratory', id: 'showcase-exploratory', label: 'Exploratory results' },
    { status: 'verified', id: 'showcase-verified', label: 'Verified findings' }
  ];
  const SHOWCASE_SPECIES = [
    { key: 'mouse', label: 'Mouse (Allen OpenScope GLO, DANDI 000253)' },
    { key: 'macaque', label: 'Macaque' }
  ];
  const VERDICT_MAP = { reproduces: 'reproduced', partial: 'mixed', does_not: 'failed' };
  const VERDICT_CLASSES = [
    { label: 'reproduced', symbol: '✓', slug: 'reproduced' },
    { label: 'reproduced (conditional)', symbol: '~', slug: 'reproduced-conditional' },
    { label: 'mixed', symbol: '~', slug: 'mixed' },
    { label: 'in progress', symbol: '…', slug: 'in-progress' },
    { label: 'not started', symbol: '○', slug: 'not-started' },
    { label: 'failed', symbol: '✗', slug: 'failed' }
  ];

  function verdictChip(label) {
    const text = isBlank(label) ? 'not started' : String(label);
    const info = VERDICT_CLASSES.find((v) => v.label === text) || VERDICT_CLASSES[4];
    return el('span', { className: `chip chip-${info.slug}`, title: text }, `${info.symbol} ${text}`);
  }

  function showcaseList(parent, label, items, build) {
    if (!Array.isArray(items) || !items.length) return;
    parent.appendChild(el('p', null, el('strong', null, `${label}:`)));
    parent.appendChild(el('ul', null, items.map((item) => {
      const li = el('li');
      build(li, item);
      return li;
    })));
  }

  function showcaseFigures(parent, figures) {
    if (!Array.isArray(figures) || !figures.length) return;
    for (const fig of figures) {
      const img = el('img', { alt: fig.caption || '', loading: 'lazy', 'data-light': fig.light, 'data-dark': fig.dark });
      figureImages.push(img);
      const cap = el('figcaption', null, fig.caption || '');
      const meta = [
        fig.units ? `units: ${fig.units}` : null,
        fig.controls ? `controls: ${fig.controls}` : null,
        fig.uncertainty ? `uncertainty: ${fig.uncertainty}` : null
      ].filter(Boolean);
      if (meta.length) cap.appendChild(el('div', 'sub', meta.join(` ${MIDDOT} `)));
      parent.appendChild(el('figure', null, img, cap));
    }
  }

  function showcaseReplications(parent, rows) {
    if (!Array.isArray(rows) || !rows.length) return;
    const cols = ['By', 'Date', 'Scope', 'Verdict', 'Paper', 'Library', 'Methods', 'Seed', 'Report SHA-256', 'Note'];
    const axisCell = (axis, mapVerdict) => {
      if (!axis || isBlank(axis.verdict)) return '';
      const label = mapVerdict ? (VERDICT_MAP[axis.verdict] || axis.verdict) : axis.verdict;
      const box = el('span', null, verdictChip(label));
      if (axis.reason) box.appendChild(el('div', 'sub', axis.reason));
      if (Array.isArray(axis.uncovered) && axis.uncovered.length) {
        box.appendChild(el('div', 'sub', `uncovered: ${axis.uncovered.join(', ')}`));
      }
      return box;
    };
    const tbody = el('tbody', null, rows.map((row) => el('tr', null, [
      el('td', null, row.by || ''),
      el('td', null, el('code', null, row.date || '')),
      el('td', null, row.scope || ''),
      el('td', null, verdictChip(row.label), ' ', el('code', null, row.verdict || '')),
      ...[['Paper', row.paper, true], ['Library', row.library, false], ['Methods', row.methods, true]]
        .map(([, axis, mapVerdict]) => el('td', null, axisCell(axis, mapVerdict))),
      el('td', null, row.seed ? el('code', null, row.seed) : el('span', 'empty', 'none')),
      el('td', null, el('code', null, row.report_sha256 ? `${row.report_sha256.slice(0, 12)}…` : '')),
      el('td', null, row.note || '')
    ])));
    parent.appendChild(el('p', null, el('strong', null, 'Independent replications:')));
    parent.appendChild(el('div', 'table-wrap', el('table', null,
      el('thead', null, el('tr', null, cols.map((c) => el('th', null, c)))),
      tbody
    )));
  }

  function showcaseCard(entry, docs, modules) {
    const dandi = entry.dandi || {};
    const jnwb = entry.jnwb || {};
    const code = entry.code || {};
    const origin = entry.origin || {};
    const card = el('article', 'panel',
      el('h5', null, entry.title),
      el('p', null, el('strong', null, 'Question: '), entry.question),
      el('p', null, el('strong', null, 'Relation to published paper: '), entry.relation_to_published),
      el('p', null, el('strong', null, 'DANDI: '), el('code', null, `${dandi.id || ''} (${dandi.version || ''})`)),
      el('p', null, el('strong', null, 'Result: '), entry.result),
      el('p', null, el('strong', null, 'Interpretation: '), entry.interpretation),
      el('p', null, el('strong', null, 'Code: '), el('code', null, `${code.location || ''} @ ${(code.commit || '').slice(0, 10)}`),
        ' ', el('strong', null, 'jnwb: '), el('code', null, (jnwb.commit || '').slice(0, 10)))
    );
    const originParts = [origin.kind, origin.author, origin.issue].filter((v) => !isBlank(v));
    if (originParts.length) card.appendChild(el('p', 'sub', 'Origin: ', originParts.join(` ${MIDDOT} `)));
    showcaseFigures(card, entry.figures);
    showcaseList(card, 'Limitations', entry.limitations, (li, t) => { li.textContent = t; });
    showcaseList(card, 'DANDI assets', dandi.assets, (li, a) => {
      li.append(el('code', null, a.asset_id), ' (sha256 ', el('code', null, `${(a.sha256 || '').slice(0, 12)}…`), ')');
    });
    showcaseList(card, 'jnwb functions', jnwb.functions, (li, name) => {
      const mod = modules[name];
      const codeEl = el('code', null, name);
      if (docs && mod) li.appendChild(el('a', { href: apiUrl(docs, mod) }, codeEl));
      else li.appendChild(codeEl);
    });
    showcaseList(card, 'Receipts', entry.receipts, (li, r) => {
      li.append(el('code', null, r.name), ' (sha256 ', el('code', null, `${(r.sha256 || '').slice(0, 12)}…`), ')');
    });
    showcaseReplications(card, entry.replications);
    showcaseList(card, 'Links', entry.links, (li, link) => {
      const a = el('a', null, link.label);
      setHref(a, link.url);
      li.appendChild(a);
    });
    return card;
  }

  function renderShowcases(data) {
    const status = document.getElementById('showcase-status');
    const showcases = lookup(data, 'showcases');
    const entries = showcases && Array.isArray(showcases.entries) ? showcases.entries : null;
    const docs = docsBase(data);
    const modules = symbolModules(data);
    if (!entries || !entries.length) {
      status.textContent = 'No showcase records yet.';
      status.hidden = false;
      SHOWCASE_GROUPS.forEach((g) => { document.getElementById(g.id).replaceChildren(); });
      return;
    }
    status.hidden = true;
    for (const g of SHOWCASE_GROUPS) {
      const container = document.getElementById(g.id);
      const blocks = [];
      for (const sp of SHOWCASE_SPECIES) {
        const rows = entries.filter((e) => e.status === g.status && e.species === sp.key);
        if (!rows.length) continue;
        blocks.push(el('h4', null, sp.label));
        rows.forEach((e) => blocks.push(showcaseCard(e, docs, modules)));
      }
      container.replaceChildren(...(blocks.length ? blocks : [emptyNote(`No ${g.label.toLowerCase()} yet.`)]));
    }
  }

  function renderRelated(data) {
    const box = document.getElementById('showcase-related');
    const entries = lookup(data, 'related');
    if (!Array.isArray(entries) || !entries.length) {
      box.replaceChildren(emptyNote('No external reproductions recorded.'));
      return;
    }
    box.replaceChildren(...entries.map((entry) => el('article', 'panel',
      el('h4', null, entry.title),
      el('p', null, el('strong', null, 'Relation to jnwb: '), entry.relation),
      el('ul', null, (Array.isArray(entry.links) ? entry.links : []).map((link) => {
        const anchor = el('a', null, link.label);
        setHref(anchor, link.url);
        return el('li', null, anchor);
      }))
    )));
  }

  // ---- validations: index & per-validation pages --------------------------

  function validationRows(data) {
    const showcases = lookup(data, 'showcases');
    const entries = showcases && Array.isArray(showcases.entries) ? showcases.entries : [];
    const deferred = lookup(data, 'deferred');
    const rows = entries.map((e) => ({ kind: 'entry', id: e.id, title: e.title, replications: e.replications || [], entry: e }));
    for (const item of Array.isArray(deferred) ? deferred : []) {
      rows.push({ kind: 'deferred', id: item.id, title: item.theme, label: item.label || 'not started', deferred: item });
    }
    return rows;
  }

  function verdictText(row) {
    if (row.kind !== 'entry') return row.label;
    return row.replications.length ? row.replications.map((r) => r.label).join(', ') : 'not started';
  }

  function renderValidationIndex(data) {
    document.getElementById('validation-legend').replaceChildren(...VERDICT_CLASSES.map((v) => verdictChip(v.label)));
    const rows = validationRows(data);
    makeTable(
      document.getElementById('validation-index-table'),
      document.getElementById('validation-index-search'),
      [
        { label: 'Validation', sort: field('title'), cell: (r) => markdownCell(r.title) },
        {
          label: 'Verdict',
          sort: verdictText,
          cell: (r) => {
            if (r.kind !== 'entry') return verdictChip(r.label);
            if (!r.replications.length) return verdictChip('not started');
            const box = el('span');
            r.replications.forEach((rep, i) => {
              if (i) box.append(' ');
              box.appendChild(verdictChip(rep.label));
            });
            return box;
          }
        },
        { label: 'Page', sort: field('id'), cell: (r) => el('a', { href: `#validation/${r.id}` }, 'Open') }
      ],
      rows,
      (r, q) => `${r.id} ${r.title} ${verdictText(r)}`.toLowerCase().includes(q)
    );
  }

  function renderValidationPages(data) {
    const box = document.getElementById('validation-pages');
    const docs = docsBase(data);
    const modules = symbolModules(data);
    box.replaceChildren(...validationRows(data).map((row) => {
      const page = el('article', { className: 'validation-page', 'data-page': row.id, hidden: true },
        el('p', null, el('a', { href: '#validation' }, '← All validations'))
      );
      if (row.kind === 'entry') {
        page.appendChild(showcaseCard(row.entry, docs, modules));
      } else {
        const d = row.deferred;
        page.append(
          el('h3', null, markdownCell(d.theme)),
          el('p', null, verdictChip(row.label)),
          el('p', null, el('strong', null, 'Defect: '), markdownCell(d.defect)),
          el('p', null, el('strong', null, 'Waits on: '), markdownCell(d.waits)),
          el('p', null, el('strong', null, 'Release: '), el('code', null, d.release))
        );
      }
      return page;
    }));
  }

  function refreshValidationRoute() {
    const h = window.location.hash.replace(/^#/, '');
    const id = h.startsWith('validation/') ? h.slice('validation/'.length) : '';
    const box = document.getElementById('validation-pages');
    let matched = false;
    Array.from(box.children).forEach((page) => {
      const on = Boolean(id) && page.getAttribute('data-page') === id;
      page.hidden = !on;
      if (on) matched = true;
    });
    document.getElementById('validation-index').hidden = matched;
    document.getElementById('validation-proof').hidden = matched;
    box.hidden = !matched;
  }

  // ---- boot ---------------------------------------------------------------

  function render(data) {
    fillSlots(data);
    renderReleases(data);
    renderCi(data);
    renderRoadmap(data);
    renderVerified(data);
    renderValidations(data);
    renderReferences(data);
    renderReleaseCounts(lookup(data, 'releases'));
    renderPerformance(data);
    renderApi(data);
    renderSkills(data);
    renderFigures(data);
    renderShowcases(data);
    renderRelated(data);
    renderValidationIndex(data);
    renderValidationPages(data);
    refreshValidationRoute();
    applyTheme(theme);
  }

  function showError(message) {
    const main = document.querySelector('main');
    if (main) main.prepend(el('div', 'panel', el('p', 'empty', message)));
  }

  function init() {
    setupTabs();
    setupCards();
    setupTheme();
    window.addEventListener('hashchange', () => {
      selectTab(hashName(), false);
      refreshValidationRoute();
    });
    fetch(DATA_URL)
      .then((res) => {
        if (!res.ok) throw new Error(`${DATA_URL} returned HTTP ${res.status}`);
        return res.json();
      })
      .then(render)
      .catch((err) => showError(`Could not load dashboard data: ${err.message}`));
  }

  init();
})();
