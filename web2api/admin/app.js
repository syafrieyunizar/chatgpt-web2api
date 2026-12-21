// ChatGPT Web2API console. Vanilla ES module, no build step, no innerHTML for data.

const API = '/admin/api';
const ROUTES = ['overview', 'accounts', 'requests', 'events', 'setup', 'playground', 'keys', 'settings'];
const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { return null; } };

const S = {
  lang: store('c2a.lang') || ((navigator.language || '').toLowerCase().startsWith('id') ? 'id' : 'en'),
  theme: store('c2a.theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'),
  route: 'overview',
  checking: true, authenticated: false, authRequired: true, csrf: '', passwordFromEnv: false, version: '',
  sessionError: null,
  overview: null, accounts: null, keys: null, settings: null, draft: null, models: null,
  requests: null, running: [], events: null,
  reqFilter: { status: '', account: '', model: '', q: '' }, evFilter: { level: '', q: '' },
  live: store('c2a.live') !== '0',
  loading: false, error: null, navOpen: false,
  chat: [], pgModel: '', pgAccount: '', pgSystem: '', pgInput: '', pgBusy: false, pgAbort: null,
  setupTab: 'curl',
};

const L = (id, en) => (S.lang === 'en' ? en : id);
const $ = (id) => document.getElementById(id);

// ── DOM helpers ───────────────────────────────────────────────────────────
function h(tag, attrs, ...children) {
  const node = document.createElement(tag);
  applyAttrs(node, attrs);
  append(node, children);
  return node;
}
function applyAttrs(node, attrs) {
  if (!attrs) return;
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2), v);
    else if (k === 'style' && typeof v === 'object') for (const [p, val] of Object.entries(v)) node.style.setProperty(p, val);
    else if (k === 'value') node.value = v;
    else if (k === 'checked') node.checked = !!v;
    else node.setAttribute(k, v === true ? '' : String(v));
  }
}
function fill(node, ...children) { node.replaceChildren(); append(node, children); return node; }
function append(node, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false || c === '') continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}
const SVGNS = 'http://www.w3.org/2000/svg';
function s(tag, attrs, ...children) {
  const node = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, String(v));
  for (const c of children.flat()) if (c) node.append(c);
  return node;
}
const ICONS = {
  overview: 'M4 13h6V4H4zM14 20h6v-9h-6zM4 20h6v-4H4zM14 7h6V4h-6z',
  accounts: 'M16 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 18.5V20M10 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM20 20v-1.5a3.5 3.5 0 0 0-2.5-3.35M15.5 4.15a3.5 3.5 0 0 1 0 6.7',
  requests: 'M4 6h16M4 12h16M4 18h10',
  events: 'M12 8v4l2.5 2.5M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z',
  setup: 'm8 9-4 3 4 3M16 9l4 3-4 3M13.5 5l-3 14',
  playground: 'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.4A8 8 0 1 1 21 12z',
  keys: 'M15 7a3 3 0 1 1-2.1 5.1L6 19H4v-2l1-1v-2h2l3.9-3.9A3 3 0 0 1 15 7z',
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  plus: 'M12 5v14M5 12h14',
  refresh: 'M20 11a8 8 0 0 0-14.9-3M4 5v3h3M4 13a8 8 0 0 0 14.9 3M20 19v-3h-3',
  copy: 'M9 9h10v10H9zM5 15V5h10',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  menu: 'M4 6h16M4 12h16M4 18h16',
  close: 'M6 6l12 12M18 6 6 18',
  external: 'M14 4h6v6M20 4l-9 9M18 14v6H4V6h6',
  download: 'M12 4v12M7 11l5 5 5-5M5 20h14',
  logout: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10',
  sun: 'M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4',
  moon: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z',
  send: 'M4 12 20 4l-6 16-3-7z',
  check: 'M5 12l5 5L20 7',
  play: 'M7 4v16l13-8z',
  stop: 'M6 6h12v12H6z',
};
const icon = (name) => s('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' }, s('path', { d: ICONS[name] || ICONS.overview }));
function isoCube(tone = 'dark') {
  const top = tone === 'dark' ? 'var(--card-bg)' : 'var(--page-bg)';
  return s('svg', { class: 'iso', viewBox: '0 0 64 64', 'aria-hidden': 'true' },
    s('path', { d: 'M32 6 56 19.5 32 33 8 19.5Z', fill: top, stroke: 'currentColor', 'stroke-width': 3, 'stroke-linejoin': 'round' }),
    s('path', { d: 'M8 19.5 32 33v25L8 44.5Z', fill: 'var(--color-border-default)', stroke: 'currentColor', 'stroke-width': 3, 'stroke-linejoin': 'round' }),
    s('path', { d: 'M56 19.5 32 33v25l24-13.5Z', fill: 'currentColor', stroke: 'currentColor', 'stroke-width': 3, 'stroke-linejoin': 'round' }));
}
function isoStack() {
  const cube = (x, y, k) => s('g', { transform: `translate(${x} ${y})` },
    s('path', { d: 'M60 0 120 34 60 68 0 34Z', fill: k ? 'var(--hero-fg)' : 'none', stroke: 'var(--hero-fg)', 'stroke-width': 2.5, 'stroke-linejoin': 'round' }),
    s('path', { d: 'M0 34 60 68v68L0 102Z', fill: 'none', stroke: 'var(--hero-fg)', 'stroke-width': 2.5, 'stroke-linejoin': 'round', opacity: 0.85 }),
    s('path', { d: 'M120 34 60 68v68l60-34Z', fill: 'var(--hero-fg)', 'fill-opacity': 0.18, stroke: 'var(--hero-fg)', 'stroke-width': 2.5, 'stroke-linejoin': 'round' }));
  return s('svg', { class: 'art', viewBox: '0 0 320 300', 'aria-hidden': 'true' }, cube(100, 0, true), cube(40, 100, false), cube(160, 100, false), cube(100, 160, false));
}

function btn(label, onclick, opts = {}) {
  const { kind = '', size = '', iconName, title, id, disabled, type = 'button', label: aria } = opts;
  const classes = ['btn', kind, size, !label && iconName ? 'icon-only' : ''].filter(Boolean).join(' ');
  return h('button', { type, class: classes, id, title: title || (!label ? aria : null), 'aria-label': aria || (!label ? title : null), disabled, onclick }, iconName ? icon(iconName) : null, label ? h('span', {}, label) : null);
}
async function busy(button, fn) {
  if (button) { button.setAttribute('aria-busy', 'true'); button.disabled = true; }
  try { return await fn(); }
  finally { if (button && button.isConnected) { button.removeAttribute('aria-busy'); button.disabled = false; } }
}
function badge(text, tone = '', plain = false) { return h('span', { class: `badge ${tone}${plain ? ' plain' : ''}` }, text); }
function field(label, control, hint, error) {
  const id = control.id || ('f_' + Math.random().toString(36).slice(2, 9));
  control.id = id;
  const hintId = hint ? id + '_hint' : null, errId = error ? id + '_err' : null;
  if (hintId || errId) control.setAttribute('aria-describedby', [hintId, errId].filter(Boolean).join(' '));
  if (error) control.setAttribute('aria-invalid', 'true');
  return h('div', { class: 'field' }, h('label', { for: id }, label), control, hint ? h('div', { class: 'hint', id: hintId }, hint) : null, error ? h('div', { class: 'error-text', id: errId, role: 'alert' }, error) : null);
}
function toggle(label, checked, onchange, opts = {}) {
  return h('label', { class: 'switch' }, h('input', { type: 'checkbox', role: 'switch', checked, disabled: opts.disabled, 'aria-describedby': opts.describedby, onchange: (e) => onchange(e.target.checked, e.target) }), h('span', {}, label));
}
function empty(title, text, action) {
  return h('div', { class: 'empty' }, s('svg', { viewBox: '0 0 64 64', 'aria-hidden': 'true' },
    s('path', { d: 'M32 6 56 19.5 32 33 8 19.5Z', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linejoin': 'round' }),
    s('path', { d: 'M8 19.5 32 33v25L8 44.5ZM56 19.5 32 33v25l24-13.5Z', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-dasharray': '4 4' })),
    h('strong', {}, title), text ? h('p', { class: 'small' }, text) : null, action || null);
}
function table(headers, rows, opts = {}) {
  return h('div', { class: 'table-wrap stacked', role: 'region', 'aria-label': opts.caption, tabindex: '0' },
    h('table', {}, h('caption', { class: 'sr-only' }, opts.caption),
      h('thead', {}, h('tr', {}, headers.map((hd) => h('th', { scope: 'col', class: hd.num ? 'num' : null }, hd.label ?? hd)))),
      h('tbody', {}, rows.map((r) => {
        const cells = r.cells || r;
        const tr = h('tr', r.onclick ? { class: 'clickable', tabindex: '0', onclick: r.onclick, onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); r.onclick(); } }, 'aria-label': r.label } : {},
          cells.map((c, i) => h('td', { 'data-label': headers[i]?.label ?? headers[i], class: headers[i]?.num ? 'num' : null }, c)));
        return tr;
      }))));
}
function copyButton(getText, label) {
  return btn(label || '', async (e) => {
    try { await navigator.clipboard.writeText(typeof getText === 'function' ? getText() : getText); toast(L('Disalin ke clipboard.', 'Copied to clipboard.')); }
    catch { toast(L('Gagal menyalin. Pilih teks lalu salin manual.', 'Copy failed. Select the text and copy it manually.'), true); }
  }, { iconName: 'copy', size: 'sm', title: L('Salin', 'Copy'), label: label ? null : L('Salin', 'Copy') });
}
function codeBlock(text, label) {
  return h('div', { class: 'code-block' }, h('pre', { class: 'code', tabindex: '0', 'aria-label': label }, h('code', {}, text)), copyButton(text));
}

// ── formatting ────────────────────────────────────────────────────────────
const num = (n) => (typeof n === 'number' ? n.toLocaleString(S.lang === 'en' ? 'en-US' : 'id-ID') : '—');
function ms(v) { if (v === null || v === undefined) return '—'; return v < 1000 ? `${v} ms` : `${(v / 1000).toFixed(v < 10000 ? 2 : 1)} s`; }
function ago(iso) {
  if (!iso) return '—';
  const t = Date.parse(iso); if (!t) return '—';
  const d = (Date.now() - t) / 1000, f = Math.abs(d), fut = d < 0;
  const unit = f < 60 ? [Math.round(f), L('dtk', 's')] : f < 3600 ? [Math.round(f / 60), L('mnt', 'm')] : f < 86400 ? [Math.round(f / 3600), L('jam', 'h')] : [Math.round(f / 86400), L('hr', 'd')];
  return fut ? L(`dalam ${unit[0]} ${unit[1]}`, `in ${unit[0]}${unit[1]}`) : L(`${unit[0]} ${unit[1]} lalu`, `${unit[0]}${unit[1]} ago`);
}
function when(iso) { return iso ? h('time', { datetime: iso, title: new Date(iso).toLocaleString() }, ago(iso)) : '—'; }
const clock = (iso) => (iso ? new Date(iso).toLocaleTimeString(S.lang === 'en' ? 'en-US' : 'id-ID', { hour12: false }) : '—');
function uptime(sec) { const d = Math.floor(sec / 86400), hr = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60); return d ? `${d}d ${hr}h` : hr ? `${hr}h ${m}m` : `${m}m`; }
const dateOnly = (iso) => (iso ? new Date(iso).toLocaleDateString(S.lang === 'en' ? 'en-US' : 'id-ID', { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
const initials = (a) => ((a.label || a.email || '?').trim()[0] || '?').toUpperCase();

function accountState(a) {
  const now = Date.now();
  if (!a.enabled) return [L('Nonaktif', 'Disabled'), 'neutral'];
  if (a.status === 'reauth_required') return [L('Perlu login ulang', 'Sign-in required'), 'err'];
  if (a.cooldownUntil && Date.parse(a.cooldownUntil) > now) return [L('Cooldown', 'Cooling down'), 'warn'];
  if (a.expiresAt && Date.parse(a.expiresAt) < now && !a.hasRefreshToken) return [L('Token kedaluwarsa', 'Token expired'), 'err'];
  if (a.active) return [L('Sedang dipakai', 'In use'), 'ok'];
  return [L('Siap', 'Ready'), 'ok'];
}
const sourceLabel = (src) => ({ oauth: L('Login browser', 'Browser sign-in'), session: L('Session JSON', 'Session JSON'), token: L('Access token', 'Access token') }[src] || src || '—');
function statusBadge(r) {
  if (r.state === 'running') return badge(L('Berjalan', 'Running'), '');
  if (r.state === 'ok') return badge(String(r.status), 'ok');
  return badge(`${r.status || 'ERR'}${r.errorCode ? ' · ' + r.errorCode : ''}`, r.status === 499 ? 'warn' : 'err');
}
const routeLabel = (r) => ({ chat: 'chat', responses: 'responses', playground: 'playground', 'account-test': L('tes akun', 'account test') }[r] || r);

// ── API ───────────────────────────────────────────────────────────────────
class ApiError extends Error { constructor(status, code, message) { super(message); this.status = status; this.code = code; } }
async function api(path, opts = {}) {
  const init = { method: opts.method || 'GET', headers: {}, credentials: 'same-origin', signal: opts.signal };
  if (init.method !== 'GET') init.headers['X-CSRF-Token'] = S.csrf;
  if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  let res;
  try { res = await fetch(API + path, init); }
  catch (e) { if (e.name === 'AbortError') throw e; throw new ApiError(0, 'NETWORK', L('Gateway tidak bisa dihubungi.', 'Cannot reach the gateway.')); }
  if (opts.raw) { if (!res.ok) await throwFrom(res); return res; }
  if (!res.ok) await throwFrom(res);
  return res.json();
}
async function throwFrom(res) {
  let data = {}; try { data = await res.json(); } catch { /* not JSON */ }
  const err = data.error || {};
  if (res.status === 401 && err.code === 'ADMIN_LOGIN_REQUIRED') { S.authenticated = false; render(); }
  throw new ApiError(res.status, err.code || `HTTP_${res.status}`, err.message || res.statusText);
}
function errText(e) {
  const map = {
    NETWORK: L('Gateway tidak bisa dihubungi. Cek prosesnya masih jalan.', 'Cannot reach the gateway. Check that it is running.'),
    CSRF_REJECTED: L('Sesi kedaluwarsa. Muat ulang halaman.', 'Session expired. Reload the page.'),
    WRONG_PASSWORD: L('Password salah.', 'Wrong password.'),
    LOGIN_THROTTLED: L('Terlalu banyak percobaan. Tunggu 5 menit.', 'Too many attempts. Wait 5 minutes.'),
    INVALID_LOGIN_STATE: L('URL ini milik sesi login lain. Pakai URL dari tab login terbaru.', 'This URL belongs to another sign-in. Use the URL from the latest sign-in tab.'),
    LOGIN_DECLINED: L('Login dibatalkan di halaman OpenAI.', 'Sign-in was cancelled on the OpenAI page.'),
    OAUTH_INVALID_GRANT: L('Kode login sudah dipakai atau kedaluwarsa. Mulai login baru.', 'The sign-in code was used or expired. Start a new sign-in.'),
    NO_ACCOUNTS: L('Belum ada akun. Tambahkan akun ChatGPT dulu.', 'No accounts yet. Add a ChatGPT account first.'),
    NO_ELIGIBLE_ACCOUNTS: L('Semua akun nonaktif, cooldown, atau perlu login ulang.', 'All accounts are disabled, cooling down or need sign-in.'),
  };
  return `${map[e?.code] || e?.message || L('Operasi gagal.', 'The operation failed.')}${e?.code ? ` (${e.code})` : ''}`;
}

let toastTimer;
function toast(msg, isErr = false) {
  const t = $('toast'); if (!t) return;
  t.textContent = msg; t.className = `toast${isErr ? ' err' : ''}`; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, isErr ? 7000 : 3500);
}

// ── session & data ────────────────────────────────────────────────────────
async function checkSession() {
  S.checking = true; S.sessionError = null;
  try {
    const res = await fetch(API + '/session', { credentials: 'same-origin' });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.authenticated) Object.assign(S, { authenticated: true, csrf: data.csrf, authRequired: data.authRequired, passwordFromEnv: data.passwordFromEnv, version: data.version });
    else { S.authenticated = false; S.authRequired = true; S.version = data.version || ''; if (res.status === 403) S.sessionError = data.error; }
  } catch { S.authenticated = false; S.sessionError = { code: 'NETWORK', message: 'Cannot reach the gateway.' }; }
  S.checking = false;
}
let loadSeq = 0;
async function load(quiet = false) {
  if (!S.authenticated) return;
  const seq = ++loadSeq, route = S.route;
  if (!quiet) { S.loading = true; S.error = null; renderMain(); }
  try {
    const tasks = [api('/overview').then((o) => { S.overview = o; S.accounts = o.accounts; })];
    if (route === 'keys') tasks.push(api('/keys').then((r) => { S.keys = r.keys; }));
    if (route === 'settings' || route === 'setup' || route === 'playground') tasks.push(api('/settings').then((r) => { S.settings = r; if (!S.draft) S.draft = structuredClone(r); }));
    if (route === 'setup' || route === 'playground' || route === 'requests') tasks.push(api('/models').then((r) => { S.models = r.models; if (!S.pgModel) S.pgModel = r.defaultModel; }));
    if (route === 'requests') tasks.push(api('/requests?' + new URLSearchParams({ limit: 300, ...Object.fromEntries(Object.entries(S.reqFilter).filter(([, v]) => v)) })).then((r) => { S.requests = r.requests; S.running = r.running; }));
    if (route === 'events') tasks.push(api('/events?' + new URLSearchParams({ limit: 500, ...(S.evFilter.level ? { level: S.evFilter.level } : {}) })).then((r) => { S.events = r.events; }));
    await Promise.all(tasks);
  } catch (e) { if (seq === loadSeq && !quiet) S.error = e; if (quiet && e.status === 401) return; }
  if (seq !== loadSeq) return;
  S.loading = false;
  renderMain();
}

// ── routing & shell ───────────────────────────────────────────────────────
function readRoute() {
  const r = (location.hash.replace(/^#\/?/, '').split('?')[0] || 'overview');
  S.route = ROUTES.includes(r) ? r : 'overview';
}
window.addEventListener('hashchange', () => { readRoute(); S.navOpen = false; S.draft = S.route === 'settings' ? null : S.draft; render(); load(); $('page-title')?.focus(); });

const NAV = () => [
  ['overview', L('Ringkasan', 'Overview')], ['accounts', L('Akun', 'Accounts')], ['requests', L('Log request', 'Request log')],
  ['events', L('Log sistem', 'System log')], ['setup', L('Setup klien', 'Client setup')], ['playground', 'Playground'],
  ['keys', L('API key', 'API keys')], ['settings', L('Pengaturan', 'Settings')],
];
const TITLES = () => ({
  overview: [L('Ringkasan', 'Overview'), L('Status gateway, akun, dan aktivitas terbaru.', 'Gateway status, accounts and recent activity.')],
  accounts: [L('Akun ChatGPT', 'ChatGPT accounts'), L('Login lewat browser, pantau kesehatan, dan atur rotasi akun.', 'Sign in through the browser, watch health and control rotation.')],
  requests: [L('Log request', 'Request log'), L('Setiap request API: akun yang dipakai, failover, latensi, dan error.', 'Every API request: account used, failovers, latency and errors.')],
  events: [L('Log sistem', 'System log'), L('Login, refresh token, cooldown, dan aksi admin.', 'Sign-ins, token refreshes, cooldowns and admin actions.')],
  setup: [L('Setup klien', 'Client setup'), L('Base URL, API key, dan contoh konfigurasi klien.', 'Base URL, API key and client configuration snippets.')],
  playground: ['Playground', L('Uji model langsung dari dashboard.', 'Try models straight from the dashboard.')],
  keys: [L('API key', 'API keys'), L('Key untuk klien yang memanggil /v1.', 'Keys for clients calling /v1.')],
  settings: [L('Pengaturan', 'Settings'), L('Routing, failover, token, upstream, log, dan keamanan.', 'Routing, failover, tokens, upstream, logging and security.')],
});

function setTheme(t) { S.theme = t; store('c2a.theme', t); document.documentElement.dataset.theme = t; render(); }
function setLang(l) { S.lang = l; store('c2a.lang', l); document.documentElement.lang = l; render(); }
function prefControls() {
  return h('div', { class: 'pref-row' },
    btn(S.lang === 'en' ? 'Bahasa Indonesia' : 'English', () => setLang(S.lang === 'en' ? 'id' : 'en'), { size: 'sm', kind: 'quiet', title: L('Ganti bahasa', 'Change language') }),
    btn('', () => setTheme(S.theme === 'dark' ? 'light' : 'dark'), { size: 'sm', kind: 'quiet', iconName: S.theme === 'dark' ? 'sun' : 'moon', label: S.theme === 'dark' ? L('Tema terang', 'Light theme') : L('Tema gelap', 'Dark theme') }));
}

function render() {
  document.documentElement.dataset.theme = S.theme;
  document.documentElement.lang = S.lang;
  const app = $('app');
  const focusedId = document.activeElement?.id;
  if (S.checking) { fill(app, h('main', { class: 'boot', 'aria-busy': 'true' }, isoCube(), h('p', {}, 'ChatGPT Web2API'))); return; }
  if (!S.authenticated) { fill(app, loginView()); return; }
  const counts = { accounts: S.accounts?.length };
  const shell = h('div', { class: `shell${S.navOpen ? ' nav-open' : ''}` },
    h('aside', { class: 'sidebar', 'aria-label': L('Navigasi utama', 'Main navigation') },
      h('a', { class: 'brand', href: '#/overview' }, h('img', { src: './logo.svg', alt: '', width: 36, height: 36 }), h('div', {}, h('strong', {}, 'ChatGPT Web2API'), h('span', {}, S.version ? `v${S.version}` : 'Console'))),
      h('nav', { class: 'nav' }, NAV().map(([r, label]) => h('a', { href: `#/${r}`, 'aria-current': S.route === r ? 'page' : null }, icon(r), h('span', {}, label), counts[r] !== undefined ? h('span', { class: 'count' }, counts[r]) : null))),
      h('div', { class: 'sidebar-foot' }, prefControls(),
        S.authRequired ? btn(L('Keluar', 'Sign out'), logout, { iconName: 'logout', kind: 'quiet', size: 'sm' }) : h('p', { class: 'small muted' }, L('Mode lokal tanpa password.', 'Local mode, no password.')))),
    h('div', { class: 'mobile-bar' }, btn('', () => { S.navOpen = !S.navOpen; render(); }, { iconName: S.navOpen ? 'close' : 'menu', label: L('Menu', 'Menu'), kind: 'quiet' }), h('strong', {}, TITLES()[S.route][0])),
    h('main', { id: 'main', class: 'main', tabindex: '-1' }));
  fill(app, shell);
  renderMain();
  if (focusedId && $(focusedId)) $(focusedId).focus();
}

function renderMain() {
  const main = $('main'); if (!main) return;
  const [title, desc] = TITLES()[S.route];
  const focusedId = document.activeElement?.id;
  const head = h('div', { class: 'page-head' }, h('div', {}, h('h1', { id: 'page-title', tabindex: '-1' }, title), h('p', {}, desc)), h('div', { class: 'actions' }, routeActions()));
  let body;
  if (S.error && !S.overview) body = h('div', { class: 'notice err', role: 'alert' }, h('div', {}, h('strong', {}, L('Gagal memuat data', 'Could not load data')), h('span', {}, errText(S.error))), btn(L('Coba lagi', 'Retry'), () => load(), { iconName: 'refresh' }));
  else if (!S.overview) body = h('div', { class: 'stack', 'aria-busy': 'true' }, h('div', { class: 'skeleton', style: { height: '120px' } }), h('div', { class: 'skeleton', style: { height: '280px' } }));
  else body = ({ overview: overviewPage, accounts: accountsPage, requests: requestsPage, events: eventsPage, setup: setupPage, playground: playgroundPage, keys: keysPage, settings: settingsPage })[S.route]();
  fill(main, head, S.error && S.overview ? h('div', { class: 'notice err', role: 'alert', style: { 'margin-bottom': 'var(--space-5)' } }, h('div', {}, errText(S.error))) : null, body);
  if (focusedId && $(focusedId) && document.activeElement === document.body) $(focusedId).focus();
}

function routeActions() {
  const live = () => toggle(L('Live', 'Live'), S.live, (v) => { S.live = v; store('c2a.live', v ? '1' : '0'); });
  switch (S.route) {
    case 'overview': return [live(), btn(L('Muat ulang', 'Refresh'), (e) => busy(e.currentTarget, () => load(true)), { iconName: 'refresh' })];
    case 'accounts': return [
      btn(L('Cek usage semua', 'Check all usage'), refreshUsageAll, { iconName: 'refresh', id: 'usage-all', disabled: !S.accounts?.length }),
      btn(L('Refresh semua token', 'Refresh all tokens'), refreshAll, { iconName: 'refresh', id: 'refresh-all', disabled: !S.accounts?.length }),
      btn(L('Import session', 'Import session'), () => importDialog(), { id: 'import-session' }),
      btn(L('Login dengan ChatGPT', 'Sign in with ChatGPT'), () => signInDialog(), { kind: 'primary', iconName: 'plus', id: 'sign-in' })];
    case 'requests': return [live(), btn(L('Ekspor JSON', 'Export JSON'), exportRequests, { iconName: 'download', disabled: !S.requests?.length }), btn(L('Hapus log', 'Clear log'), clearRequests, { kind: 'danger', iconName: 'trash', disabled: !S.requests?.length })];
    case 'events': return [live()];
    case 'keys': return btn(L('Buat key', 'Create key'), createKeyDialog, { kind: 'primary', iconName: 'plus', id: 'create-key' });
    default: return [];
  }
}

// ── login view ────────────────────────────────────────────────────────────
function loginView() {
  let error = null;
  const pw = h('input', { class: 'input', type: 'password', id: 'admin-password', autocomplete: 'current-password', required: true, minlength: 1 });
  const errBox = h('div', { role: 'alert', 'aria-live': 'assertive' });
  const submit = btn(L('Masuk', 'Sign in'), null, { kind: 'primary', type: 'submit', id: 'login-submit' });
  const blocked = S.sessionError?.code === 'ADMIN_PASSWORD_REQUIRED';
  const form = h('form', { novalidate: true, onsubmit: async (e) => {
    e.preventDefault();
    if (!pw.value) { pw.setAttribute('aria-invalid', 'true'); fill(errBox, h('p', { class: 'error-text' }, L('Masukkan password admin.', 'Enter the admin password.'))); pw.focus(); return; }
    await busy(submit, async () => {
      try {
        const data = await api('/login', { method: 'POST', body: { password: pw.value } });
        Object.assign(S, { authenticated: true, csrf: data.csrf, authRequired: data.authRequired, passwordFromEnv: data.passwordFromEnv, version: data.version });
        render(); load();
      } catch (err) { error = err; pw.setAttribute('aria-invalid', 'true'); fill(errBox, h('p', { class: 'error-text' }, errText(error))); pw.select(); }
    });
  } },
    h('div', {}, h('h2', {}, L('Masuk ke konsol', 'Sign in to the console')), h('p', { class: 'muted small' }, L('Gunakan password admin gateway ini.', 'Use this gateway\'s admin password.'))),
    blocked ? h('div', { class: 'notice warn' }, h('div', {}, h('strong', {}, L('Password admin belum diset', 'Admin password not set')),
      h('span', { class: 'small' }, L('Akses dari jaringan butuh password. Jalankan di server: ', 'Network access needs a password. On the server run: ')), h('code', {}, 'python3 chatgpt_web2api.py set-password'),
      h('span', { class: 'small' }, L('atau set env GATEWAY_ADMIN_PASSWORD, lalu restart. Bisa juga buka dashboard dari mesin server (localhost).', 'or set GATEWAY_ADMIN_PASSWORD, then restart. You can also open the dashboard on the server itself (localhost).')))) : null,
    S.sessionError?.code === 'NETWORK' ? h('div', { class: 'notice err' }, h('div', {}, errText(S.sessionError))) : null,
    field(L('Password admin', 'Admin password'), pw), errBox, submit,
    h('div', { class: 'pref-row' }, prefControls()));
  return h('div', { class: 'login' },
    h('section', { class: 'login-hero', 'aria-label': 'ChatGPT Web2API' },
      h('div', { class: 'row' }, h('img', { src: './logo.svg', alt: '', width: 40, height: 40 }), h('strong', {}, 'ChatGPT Web2API')),
      isoStack(),
      h('div', { class: 'stack' }, h('h1', {}, L('Semua akun ChatGPT. Satu endpoint.', 'Every ChatGPT account. One endpoint.')),
        h('p', {}, L('Login lewat browser, rotasi multi-akun dengan failover, dan log lengkap — kompatibel OpenAI.', 'Browser sign-in, multi-account rotation with failover and full logs — OpenAI-compatible.')))),
    h('main', { class: 'login-form', id: 'main' }, form));
}
async function logout() {
  try { await api('/logout', { method: 'POST' }); } catch { /* ignore */ }
  Object.assign(S, { authenticated: false, csrf: '', overview: null, accounts: null, keys: null, settings: null, draft: null, requests: null, events: null });
  render();
}

// ── overview ──────────────────────────────────────────────────────────────
function overviewPage() {
  const o = S.overview, m = o.metrics, av = o.availability;
  const success = m.totalRequests ? Math.round((m.success / m.totalRequests) * 1000) / 10 : null;
  const checklist = [
    [av.total > 0, L('Tambah akun ChatGPT', 'Add a ChatGPT account'), L('Login lewat browser di halaman Akun.', 'Sign in through the browser on Accounts.'), '#/accounts'],
    [o.keyCount > 0 || !o.requireApiKey, L('Buat API key', 'Create an API key'), L('Klien memakai key ini di header Authorization.', 'Clients send it in the Authorization header.'), '#/keys'],
    [m.totalRequests > 0, L('Hubungkan klien', 'Connect a client'), L('Salin base URL dan contoh konfigurasi.', 'Copy the base URL and a config snippet.'), '#/setup'],
  ];
  const ready = av.eligible > 0;
  return h('div', { class: 'stack' },
    !S.authRequired ? h('div', { class: 'notice warn' }, h('div', {}, h('strong', {}, L('Password admin belum diset', 'No admin password yet')), h('span', { class: 'small' }, L('Dashboard hanya bisa dibuka dari mesin ini. Set password agar aman diakses dari jaringan.', 'The console only opens from this machine. Set a password to use it over the network.'))), h('a', { class: 'btn sm', href: '#/settings' }, h('span', {}, L('Set password', 'Set password')))) : null,
    checklist.some((c) => !c[0]) ? h('section', { class: 'card', 'aria-labelledby': 'onboard-h' },
      h('div', { class: 'card-head' }, h('div', {}, h('h2', { id: 'onboard-h' }, L('Mulai dalam 3 langkah', 'Get started in 3 steps')), h('p', {}, L('Selesaikan langkah berikut untuk melayani request pertama.', 'Finish these steps to serve the first request.')))),
      h('ol', { class: 'steps' }, checklist.map(([done, title, text, href]) => h('li', { class: done ? 'done' : null }, h('div', {}, h('strong', {}, title, done ? h('span', { class: 'sr-only' }, L(' (selesai)', ' (done)')) : null), h('span', { class: 'small muted' }, text), !done ? h('a', { class: 'btn sm', href, style: { 'justify-self': 'start' } }, h('span', {}, L('Buka', 'Open'))) : null))))) : null,
    h('div', { class: 'grid stats' },
      statCard(L('Status', 'Status'), ready ? L('Siap', 'Ready') : L('Belum siap', 'Not ready'), ready ? L(`${av.eligible} akun siap melayani`, `${av.eligible} account(s) can serve`) : L('Tidak ada akun yang bisa dipakai', 'No account can serve'), ready ? 'ok' : 'err'),
      statCard(L('Akun', 'Accounts'), `${av.eligible}/${av.total}`, [av.coolingDown ? L(`${av.coolingDown} cooldown`, `${av.coolingDown} cooling`) : null, av.reauthRequired ? L(`${av.reauthRequired} perlu login`, `${av.reauthRequired} need sign-in`) : null].filter(Boolean).join(' · ') || L('Semua sehat', 'All healthy')),
      statCard(L('Total request', 'Total requests'), num(m.totalRequests), L(`${m.running} berjalan · uptime ${uptime(o.uptimeSeconds)}`, `${m.running} running · up ${uptime(o.uptimeSeconds)}`)),
      statCard(L('Tingkat sukses', 'Success rate'), success === null ? '—' : `${success}%`, L(`${num(m.errors)} error · ${num(m.failovers)} failover`, `${num(m.errors)} errors · ${num(m.failovers)} failovers`)),
      statCard(L('Latensi p50 / p95', 'Latency p50 / p95'), ms(m.latencyP50Ms), `p95 ${ms(m.latencyP95Ms)}`)),
    h('div', { class: 'grid cols-2' },
      h('section', { class: 'card', 'aria-labelledby': 'chart-h' }, h('div', { class: 'card-head' }, h('div', {}, h('h2', { id: 'chart-h' }, L('Request 24 jam', 'Requests, last 24 h'))), h('div', { class: 'legend' }, h('span', {}, h('i'), L('Sukses', 'Success')), h('span', {}, h('i', { class: 'e' }), L('Error', 'Errors')))), hourlyChart(m.hourly)),
      h('section', { class: 'card', 'aria-labelledby': 'acc-h' }, h('div', { class: 'card-head' }, h('h2', { id: 'acc-h' }, L('Kesehatan akun', 'Account health')), h('a', { href: '#/accounts', class: 'small' }, L('Kelola', 'Manage'))),
        o.accounts.length ? h('ul', { class: 'timeline' }, o.accounts.slice(0, 8).map((a) => { const [label, tone] = accountState(a); return h('li', { class: tone === 'ok' ? 'ok' : tone === 'err' ? 'err' : 'warn' }, h('div', {}, h('div', { class: 'row between' }, h('span', { class: 'truncate' }, h('strong', {}, a.label), ' ', h('span', { class: 'muted' }, a.plan ? `· ${a.plan}` : '')), badge(label, tone)), h('span', { class: 'muted' }, L(`${num(a.requests || 0)} request · terakhir dipakai `, `${num(a.requests || 0)} requests · last used `), when(a.lastUsedAt)))); }))
          : empty(L('Belum ada akun', 'No accounts yet'), L('Login dengan akun ChatGPT untuk mulai.', 'Sign in with a ChatGPT account to start.'), h('a', { class: 'btn primary', href: '#/accounts' }, h('span', {}, L('Tambah akun', 'Add account')))))),
    h('div', { class: 'grid cols-2' },
      h('section', { class: 'card flush', 'aria-labelledby': 'rr-h' }, h('div', { class: 'card-head' }, h('h2', { id: 'rr-h' }, L('Request terbaru', 'Recent requests')), h('a', { href: '#/requests', class: 'small' }, L('Semua log', 'Full log'))),
        o.recentRequests.length ? requestTable(o.recentRequests, true) : empty(L('Belum ada request', 'No requests yet'), L('Request dari klien akan muncul di sini.', 'Client requests show up here.'))),
      h('section', { class: 'card', 'aria-labelledby': 're-h' }, h('div', { class: 'card-head' }, h('h2', { id: 're-h' }, L('Event terbaru', 'Recent events')), h('a', { href: '#/events', class: 'small' }, L('Log sistem', 'System log'))),
        o.recentEvents.length ? eventTimeline(o.recentEvents) : empty(L('Belum ada event', 'No events yet')))));
}
function statCard(label, value, sub, tone) {
  return h('div', { class: 'card stat' }, h('div', { class: 'label' }, isoCube(), label), h('div', { class: 'value' }, tone ? badge(value, tone) : value), h('div', { class: 'sub' }, sub));
}
function hourlyChart(hourly) {
  const max = Math.max(1, ...hourly.map((x) => x.requests));
  const total = hourly.reduce((a, x) => a + x.requests, 0);
  return h('div', {},
    h('div', { class: 'chart', role: 'img', 'aria-label': L(`${total} request dalam 24 jam terakhir`, `${total} requests in the last 24 hours`) },
      hourly.map((x) => h('div', { class: 'col', title: `${new Date(x.start).toLocaleString()} · ${x.requests} req · ${x.errors} err` },
        h('span', { style: { height: `${((x.requests - x.errors) / max) * 100}%` } }), h('span', { class: 'e', style: { height: `${(x.errors / max) * 100}%` } })))),
    h('div', { class: 'chart-axis', 'aria-hidden': 'true' }, h('span', {}, L('24 jam lalu', '24 h ago')), h('span', {}, L('sekarang', 'now'))),
    h('details', { class: 'small' }, h('summary', {}, L('Lihat sebagai tabel', 'View as table')),
      table([L('Jam mulai', 'Hour'), { label: 'Request', num: true }, { label: 'Error', num: true }], hourly.filter((x) => x.requests).map((x) => [clock(x.start), num(x.requests), num(x.errors)]), { caption: L('Request per jam', 'Requests per hour') })));
}

// ── accounts ──────────────────────────────────────────────────────────────
function accountsPage() {
  const list = S.accounts || [];
  if (!list.length) return h('section', { class: 'card' }, empty(L('Belum ada akun ChatGPT', 'No ChatGPT accounts yet'),
    L('Klik "Login dengan ChatGPT", masuk di tab browser, selesai. Akun dipakai bergiliran dengan failover otomatis.', 'Click "Sign in with ChatGPT", log in in the browser tab, done. Accounts rotate with automatic failover.'),
    h('div', { class: 'row' }, btn(L('Login dengan ChatGPT', 'Sign in with ChatGPT'), () => signInDialog(), { kind: 'primary', iconName: 'plus' }), btn(L('Import session JSON', 'Import session JSON'), () => importDialog()))));
  return h('div', { class: 'grid cards' }, list.map(accountCard));
}
// ── usage limits and billing ──────────────────────────────────────────────
function windowName(w) {
  const sec = w.windowSec || 0;
  let base;
  if (sec === 604800) base = L('Mingguan', 'Weekly');
  else if (sec && sec % 86400 === 0) base = sec === 86400 ? L('Harian', 'Daily') : L(`${sec / 86400} hari`, `${sec / 86400}-day`);
  else if (sec && sec >= 3600) base = L(`${Math.round(sec / 3600)} jam`, `${Math.round(sec / 3600)}-hour`);
  else if (sec) base = L(`${Math.round(sec / 60)} menit`, `${Math.round(sec / 60)}-min`);
  else base = w.name.endsWith('secondary') ? L('Sekunder', 'Secondary') : L('Utama', 'Primary');
  return w.label ? `${w.label} · ${base}` : base;
}
function usageTone(pct) { return pct <= 10 ? 'err' : pct <= 25 ? 'warn' : 'ok'; }
function usageRow(w) {
  const left = Math.max(0, Math.min(100, w.remainingPercent ?? 100 - (w.usedPercent || 0)));
  const tone = usageTone(left), name = windowName(w);
  return h('div', { class: 'usage-row' },
    h('div', { class: 'usage-line' }, h('span', {}, name), h('b', { class: `tone-${tone}` }, L(`${Math.round(left)}% sisa`, `${Math.round(left)}% left`))),
    h('div', { class: `meter tone-${tone}`, role: 'meter', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': String(Math.round(left)), 'aria-label': L(`Sisa usage ${name}`, `${name} usage left`) }, h('span', { style: { width: `${left}%` } })),
    w.resetAt ? h('span', { class: 'usage-reset' }, L('Reset ', 'Resets '), when(w.resetAt)) : null);
}
function creditsText(c) {
  if (!c || !(c.hasCredits || c.unlimited)) return null;
  return c.unlimited ? L('Tak terbatas', 'Unlimited') : String(c.balance ?? '—');
}
function billingInfo(a) {
  const sub = a.subscription || {};
  const until = sub.expiresAt || sub.renewsAt || a.subscriptionUntil || null;
  if (sub.active === false && !until) return h('span', { class: 'muted' }, L('Tidak ada langganan aktif', 'No active subscription'));
  if (!until) return h('span', { class: 'muted' }, String(a.plan || '').toLowerCase() === 'free' ? L('Gratis, tanpa billing', 'Free, no billing') : L('Belum diketahui', 'Unknown'));
  const past = Date.parse(until) < Date.now();
  const renew = sub.willRenew === true ? L(' · diperpanjang otomatis', ' · auto-renews') : sub.willRenew === false ? L(' · tidak diperpanjang', ' · will not renew') : '';
  return h('span', { class: past ? 'tone-err' : null }, h('time', { datetime: until, title: new Date(until).toLocaleString() }, dateOnly(until)), h('span', { class: 'muted' }, ` (${ago(until)})${renew}`));
}
function usageBlock(a, { all = false } = {}) {
  const u = a.usage;
  const windows = (u?.windows || []).filter((w) => all || !w.label);
  const refresh = btn(null, (e) => refreshUsage(a, e.currentTarget), { size: 'sm', kind: 'quiet', iconName: 'refresh', title: L('Perbarui usage', 'Update usage'), disabled: !a.hasAccessToken });
  const head = h('div', { class: 'usage-head' }, h('strong', {}, L('Sisa usage', 'Usage left')),
    h('span', { class: 'small muted' }, a.usageCheckedAt ? when(a.usageCheckedAt) : L('belum dicek', 'not checked')), refresh);
  let bodyEl;
  if (windows.length) bodyEl = windows.map(usageRow);
  else if (a.usageError) bodyEl = h('p', { class: 'small tone-err break' }, a.usageError);
  else if (u) bodyEl = h('p', { class: 'small muted' }, u.limitReached ? L('Batas tercapai.', 'Limit reached.') : L('Tidak ada batas yang dilaporkan.', 'No limits reported.'));
  else bodyEl = h('p', { class: 'small muted' }, L('Klik tombol perbarui untuk memuat sisa usage.', 'Use the update button to load remaining usage.'));
  const credits = creditsText(u?.credits);
  return h('div', { class: 'usage', role: 'group', 'aria-label': L('Usage dan billing', 'Usage and billing') }, head,
    u?.limitReached ? h('div', { class: 'notice warn small' }, h('div', {}, L('Batas usage tercapai', 'Usage limit reached') + (u.reachedType ? ` · ${u.reachedType}` : ''))) : null,
    bodyEl,
    h('dl', { class: 'kv' },
      h('dt', {}, L('Billing berakhir', 'Billing ends')), h('dd', {}, billingInfo(a)),
      credits !== null ? [h('dt', {}, L('Kredit', 'Credits')), h('dd', {}, credits)] : null,
      a.usageError && windows.length ? [h('dt', {}, L('Catatan', 'Note')), h('dd', { class: 'small break muted' }, a.usageError)] : null));
}
async function refreshUsage(a, b) {
  await busy(b, async () => {
    try { const r = await api(`/accounts/${a.id}/usage`, { method: 'POST' }); r.ok ? toast(L('Usage diperbarui.', 'Usage updated.')) : toast(L('Usage belum lengkap: ', 'Usage incomplete: ') + (r.error || ''), true); }
    catch (e) { toast(errText(e), true); }
    await load(true);
  });
}
async function refreshUsageAll(e) {
  await busy(e.currentTarget, async () => {
    try { const r = await api('/accounts/usage-all', { method: 'POST' }); const vals = Object.values(r.results || {}); toast(L(`Usage ${vals.filter((v) => v.ok).length}/${vals.length} akun diperbarui.`, `Usage updated for ${vals.filter((v) => v.ok).length}/${vals.length} accounts.`), vals.some((v) => !v.ok)); }
    catch (err) { toast(errText(err), true); }
    await load(true);
  });
}

function accountCard(a) {
  const [label, tone] = accountState(a);
  const cooling = a.cooldownUntil && Date.parse(a.cooldownUntil) > Date.now();
  const testBtn = btn(L('Tes', 'Test'), (e) => testAccount(a, e.currentTarget), { size: 'sm', iconName: 'play', disabled: !a.hasAccessToken });
  return h('article', { class: `card account interactive${tone === 'err' ? ' is-error' : ''}`, 'aria-labelledby': `acc-${a.id}` },
    h('div', { class: 'account-top' }, h('div', { class: 'avatar', 'aria-hidden': 'true' }, initials(a)),
      h('div', { class: 'account-title' }, h('strong', { id: `acc-${a.id}`, class: 'truncate', title: a.label }, a.label), h('span', { class: 'small muted truncate', title: a.email || '' }, a.email || L('Email tidak diketahui', 'Email unknown'))),
      toggle(h('span', { class: 'sr-only' }, L(`Aktifkan ${a.label}`, `Enable ${a.label}`)), a.enabled, (v, el) => patchAccount(a, { enabled: v }, el))),
    h('div', { class: 'row' }, badge(label, tone), a.plan ? badge(a.plan, 'neutral', true) : null, badge(sourceLabel(a.source), 'neutral', true), a.priority ? badge(`${L('Prioritas', 'Priority')} ${a.priority}`, 'neutral', true) : null),
    h('div', { class: 'account-stats' },
      h('div', {}, h('b', {}, num(a.requests || 0)), h('span', {}, L('Request', 'Requests'))),
      h('div', {}, h('b', {}, a.requests ? `${Math.round(((a.successes || 0) / a.requests) * 100)}%` : '—'), h('span', {}, L('Sukses', 'Success'))),
      h('div', {}, h('b', {}, `${a.active || 0}`), h('span', {}, L('Aktif', 'Active')))),
    usageBlock(a),
    h('dl', { class: 'kv' },
      h('dt', {}, L('Token berakhir', 'Token expires')), h('dd', {}, a.expiresAt ? when(a.expiresAt) : '—', a.hasRefreshToken ? h('span', { class: 'muted' }, L(' · auto-refresh', ' · auto-refresh')) : h('span', { class: 'muted' }, L(' · tanpa refresh', ' · no refresh'))),
      h('dt', {}, L('Terakhir dipakai', 'Last used')), h('dd', {}, when(a.lastUsedAt)),
      cooling ? [h('dt', {}, L('Cooldown sampai', 'Cooldown until')), h('dd', {}, when(a.cooldownUntil), a.cooldownReason ? ` · ${a.cooldownReason}` : '')] : null,
      a.lastError ? [h('dt', {}, L('Error terakhir', 'Last error')), h('dd', { class: 'break' }, a.lastError, ' · ', when(a.lastErrorAt))] : null),
    h('div', { class: 'account-actions' },
      testBtn,
      btn(L('Cek', 'Check'), (e) => checkAccount(a, e.currentTarget), { size: 'sm', disabled: !a.hasAccessToken, title: L('Cek tanpa generate: /me dan daftar model', 'Check without generating: /me and model list') }),
      btn(L('Refresh token', 'Refresh token'), (e) => refreshAccount(a, e.currentTarget), { size: 'sm', iconName: 'refresh', disabled: !a.hasRefreshToken }),
      cooling ? btn(L('Hapus cooldown', 'Clear cooldown'), (e) => clearCooldown(a, e.currentTarget), { size: 'sm' }) : null,
      a.status === 'reauth_required' || !a.hasRefreshToken ? btn(L('Login ulang', 'Sign in again'), () => signInDialog(a), { size: 'sm', kind: 'primary' }) : null,
      btn(L('Detail', 'Details'), () => accountDrawer(a), { size: 'sm', kind: 'quiet' })));
}
async function patchAccount(a, patch, el) {
  try { const r = await api(`/accounts/${a.id}`, { method: 'PATCH', body: patch }); Object.assign(a, r.account); toast(L('Akun diperbarui.', 'Account updated.')); await load(true); }
  catch (e) { if (el && 'checked' in el && 'enabled' in patch) el.checked = !patch.enabled; toast(errText(e), true); }
}
async function testAccount(a, b) {
  await busy(b, async () => {
    try {
      const r = await api(`/accounts/${a.id}/test`, { method: 'POST', body: { model: S.overview?.defaultModel } });
      const reply = r.choices?.[0]?.message?.content || '';
      toast(L(`Tes berhasil: "${reply.slice(0, 60)}"`, `Test passed: "${reply.slice(0, 60)}"`));
    } catch (e) { toast(L('Tes gagal: ', 'Test failed: ') + errText(e), true); }
    await load(true);
  });
}
async function checkAccount(a, b) {
  await busy(b, async () => {
    try { const r = await api(`/accounts/${a.id}/check`, { method: 'POST' }); r.ok ? toast(L(`Akun sehat. ${r.models?.length || 0} model tersedia.`, `Account healthy. ${r.models?.length || 0} models available.`)) : toast(L('Cek gagal: ', 'Check failed: ') + r.error, true); }
    catch (e) { toast(errText(e), true); }
    await load(true);
  });
}
async function refreshAccount(a, b) {
  await busy(b, async () => {
    try { await api(`/accounts/${a.id}/refresh`, { method: 'POST' }); toast(L('Token diperbarui.', 'Token refreshed.')); }
    catch (e) { toast(L('Refresh gagal: ', 'Refresh failed: ') + errText(e), true); }
    await load(true);
  });
}
async function clearCooldown(a, b) {
  await busy(b, async () => { try { await api(`/accounts/${a.id}/cooldown`, { method: 'DELETE' }); toast(L('Cooldown dihapus.', 'Cooldown cleared.')); } catch (e) { toast(errText(e), true); } await load(true); });
}
async function refreshAll(e) {
  await busy(e.currentTarget, async () => {
    try { const r = await api('/accounts/refresh-all', { method: 'POST' }); const vals = Object.values(r.results); toast(L(`${vals.filter(Boolean).length}/${vals.length} token diperbarui.`, `${vals.filter(Boolean).length}/${vals.length} tokens refreshed.`), vals.some((v) => !v)); }
    catch (err) { toast(errText(err), true); }
    await load(true);
  });
}

// Dialog helper: builds a modal <dialog>, restores focus to the opener on close.
function openDialog(build, opts = {}) {
  const opener = document.activeElement;
  const dlg = h('dialog', { class: opts.wide ? 'wide' : null, 'aria-labelledby': 'dlg-title' });
  const close = () => dlg.close();
  dlg.addEventListener('close', () => { opts.onClose?.(); dlg.remove(); if (opener?.isConnected) opener.focus(); });
  dlg.addEventListener('click', (e) => { if (e.target === dlg && !opts.sticky) close(); });
  const paint = () => fill(dlg, h('div', { class: 'dialog-body' }, build({ close, paint, dlg })));
  paint();
  document.body.append(dlg);
  dlg.showModal();
  return { dlg, close, paint };
}
function dialogHead(title, desc, close) {
  return h('div', { class: 'dialog-head' }, h('div', {}, h('h2', { id: 'dlg-title' }, title), desc ? h('p', {}, desc) : null), btn('', close, { iconName: 'close', kind: 'quiet', size: 'sm', label: L('Tutup', 'Close') }));
}
function confirmDialog(title, text, confirmLabel, onConfirm, danger = true) {
  openDialog(({ close }) => {
    const ok = btn(confirmLabel, async (e) => { await busy(e.currentTarget, onConfirm); close(); }, { kind: danger ? 'danger' : 'primary' });
    return [dialogHead(title, null, close), h('p', {}, text), h('div', { class: 'dialog-foot' }, btn(L('Batal', 'Cancel'), close), ok)];
  });
}

function signInDialog(reauth = null) {
  let flow = null, error = null, label = reauth?.label || '', pasted = '', timer = null, done = false;
  const stopPoll = () => { clearInterval(timer); timer = null; };
  const ctl = openDialog(({ close, paint }) => {
    const start = async (b) => busy(b, async () => {
      error = null;
      try { flow = await api('/accounts/login', { method: 'POST', body: { label: label || undefined, accountId: reauth?.id } }); }
      catch (e) { error = e; }
      paint();
      if (flow) { stopPoll(); timer = setInterval(poll, 2000); $('open-signin')?.focus(); }
    });
    const poll = async () => {
      if (!flow) return;
      try {
        const f = await api(`/accounts/login/${flow.id}`);
        flow = f;
        if (f.status === 'completed') { done = true; stopPoll(); toast(L('Akun berhasil ditambahkan.', 'Account added.')); close(); location.hash = '#/accounts'; load(true); }
        else if (f.status === 'failed' || f.status === 'cancelled') { stopPoll(); paint(); }
      } catch (e) { if (e.code === 'LOGIN_FLOW_NOT_FOUND') { stopPoll(); error = e; paint(); } }
    };
    const complete = async (b) => {
      if (!pasted.trim()) { error = { code: 'INVALID_CALLBACK_URL', message: L('Tempel URL lengkap dari address bar.', 'Paste the full URL from the address bar.') }; paint(); $('callback-url')?.focus(); return; }
      await busy(b, async () => {
        try { await api(`/accounts/login/${flow.id}/callback`, { method: 'POST', body: { callbackUrl: pasted } }); await poll(); }
        catch (e) { error = e; paint(); $('callback-url')?.focus(); }
      });
    };
    const title = reauth ? L(`Login ulang: ${reauth.label}`, `Sign in again: ${reauth.label}`) : L('Login dengan ChatGPT', 'Sign in with ChatGPT');
    const desc = L('Login aman lewat halaman resmi OpenAI (OAuth + PKCE). Password tidak pernah melewati gateway ini.', 'Secure sign-in on the official OpenAI page (OAuth + PKCE). Your password never passes through this gateway.');
    if (!flow) {
      const input = h('input', { class: 'input', id: 'signin-label', value: label, maxlength: 80, placeholder: L('mis. Akun kerja', 'e.g. Work account'), oninput: (e) => { label = e.target.value; }, onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); start($('signin-start')); } } });
      return [dialogHead(title, desc, close),
        reauth ? null : field(L('Nama akun (opsional)', 'Account name (optional)'), input, L('Kosongkan untuk memakai email akun.', 'Leave empty to use the account email.')),
        error ? h('div', { class: 'notice err', role: 'alert' }, h('div', {}, errText(error))) : null,
        h('div', { class: 'dialog-foot' }, btn(L('Batal', 'Cancel'), close), btn(L('Mulai login', 'Start sign-in'), (e) => start(e.currentTarget), { kind: 'primary', id: 'signin-start' }))];
    }
    const failed = flow.status === 'failed' || flow.status === 'cancelled';
    const cbInput = h('input', { class: 'input mono', id: 'callback-url', value: pasted, placeholder: 'http://localhost:1455/auth/callback?code=…&state=…', autocomplete: 'off', spellcheck: 'false', oninput: (e) => { pasted = e.target.value; } });
    return [dialogHead(title, desc, close),
      h('ol', { class: 'steps' },
        h('li', {}, h('div', {}, h('strong', {}, L('Buka halaman login OpenAI', 'Open the OpenAI sign-in page')), h('span', { class: 'small muted' }, L('Masuk dengan akun ChatGPT yang mau ditambahkan. Tab baru akan terbuka.', 'Log in with the ChatGPT account to add. A new tab opens.')),
          h('a', { class: 'btn primary', id: 'open-signin', href: flow.authorizationUrl, target: '_blank', rel: 'noopener noreferrer', style: { 'justify-self': 'start' } }, icon('external'), h('span', {}, L('Buka login ChatGPT', 'Open ChatGPT sign-in'))))),
        h('li', {}, h('div', {}, h('strong', {}, L('Tunggu otomatis selesai', 'Wait for it to finish')),
          flow.loopback ? h('span', { class: 'small muted' }, L('Kalau browser ini di mesin yang sama dengan gateway, login selesai otomatis setelah kamu klik Continue.', 'If this browser runs on the same machine as the gateway, sign-in finishes on its own after you click Continue.'))
            : h('span', { class: 'small muted' }, L(`Listener otomatis tidak aktif (${flow.loopbackError || 'port 1455'}). Pakai langkah 3.`, `Automatic listener is off (${flow.loopbackError || 'port 1455'}). Use step 3.`)),
          h('div', { class: 'row', role: 'status', 'aria-live': 'polite' }, failed ? badge(flow.error || L('Gagal', 'Failed'), 'err') : badge(L('Menunggu login…', 'Waiting for sign-in…'), 'warn')))),
        h('li', {}, h('div', {}, h('strong', {}, L('Gateway di server? Tempel URL callback', 'Gateway on a server? Paste the callback URL')),
          h('span', { class: 'small muted' }, L('Setelah login, browser membuka localhost:1455 dan menampilkan "tidak bisa terhubung". Itu normal. Salin URL lengkap dari address bar lalu tempel di sini.', 'After sign-in, the browser opens localhost:1455 and shows "can\'t connect". That is expected. Copy the full URL from the address bar and paste it here.')),
          field(L('URL callback', 'Callback URL'), cbInput, null, error ? errText(error) : null),
          btn(L('Selesaikan login', 'Complete sign-in'), (e) => complete(e.currentTarget), { id: 'complete-signin', disabled: failed })))),
      h('div', { class: 'dialog-foot' }, failed ? btn(L('Ulangi dari awal', 'Start over'), () => { flow = null; error = null; pasted = ''; paint(); }) : null, btn(L('Tutup', 'Close'), close))];
  }, { sticky: true, onClose: () => { stopPoll(); if (flow && !done && flow.status === 'pending') api(`/accounts/login/${flow.id}`, { method: 'DELETE' }).catch(() => {}); } });
  return ctl;
}

function importDialog() {
  let text = '', label = '', error = null;
  openDialog(({ close, paint }) => {
    const ta = h('textarea', { class: 'textarea mono', id: 'import-json', rows: 8, placeholder: '{"user":{…},"accessToken":"eyJ…","sessionToken":"…"}', value: text, oninput: (e) => { text = e.target.value; }, spellcheck: 'false' });
    const submit = async (b) => {
      if (!text.trim()) { error = { code: 'INVALID_IMPORT', message: L('Tempel JSON session dulu.', 'Paste the session JSON first.') }; paint(); $('import-json')?.focus(); return; }
      await busy(b, async () => {
        try { await api('/accounts/import', { method: 'POST', body: { session: text, label: label || undefined } }); toast(L('Akun diimpor.', 'Account imported.')); close(); load(true); }
        catch (e) { error = e; paint(); $('import-json')?.focus(); }
      });
    };
    return [dialogHead(L('Import session JSON', 'Import session JSON'), L('Cadangan kalau login browser tidak bisa dipakai. Token dari session tidak bisa auto-refresh tanpa sessionToken.', 'Fallback when browser sign-in is not possible. Without a sessionToken the access token cannot auto-refresh.'), close),
      h('ol', { class: 'steps' },
        h('li', {}, h('div', {}, h('span', {}, L('Login ke chatgpt.com di browser, lalu buka:', 'Log in to chatgpt.com, then open:')), h('a', { href: 'https://chatgpt.com/api/auth/session', target: '_blank', rel: 'noopener noreferrer', class: 'mono' }, 'https://chatgpt.com/api/auth/session'))),
        h('li', {}, h('div', {}, h('span', {}, L('Salin seluruh JSON dan tempel di bawah.', 'Copy the whole JSON and paste it below.'))))),
      field(L('Nama akun (opsional)', 'Account name (optional)'), h('input', { class: 'input', id: 'import-label', maxlength: 80, value: label, oninput: (e) => { label = e.target.value; } })),
      field('Session JSON', ta, L('Juga menerima accessToken mentah (eyJ…).', 'A bare accessToken (eyJ…) also works.'), error ? errText(error) : null),
      h('div', { class: 'dialog-foot' }, btn(L('Batal', 'Cancel'), close), btn(L('Import', 'Import'), (e) => submit(e.currentTarget), { kind: 'primary' }))];
  });
}

function accountDrawer(a) {
  openDialog(({ close, paint }) => {
    const details = h('div', { class: 'stack' }, h('div', { class: 'skeleton', style: { height: '120px' } }));
    api(`/accounts/${a.id}`).then((r) => {
      const acc = r.account;
      fill(details, 
        h('dl', { class: 'kv' },
          h('dt', {}, 'ID'), h('dd', { class: 'mono' }, acc.id),
          h('dt', {}, 'Email'), h('dd', {}, acc.email || '—'),
          h('dt', {}, L('Plan', 'Plan')), h('dd', {}, acc.plan || '—'),
          h('dt', {}, 'ChatGPT account'), h('dd', { class: 'mono' }, acc.chatgptAccountId || '—'),
          h('dt', {}, L('Sumber', 'Source')), h('dd', {}, sourceLabel(acc.source)),
          h('dt', {}, L('Dibuat', 'Created')), h('dd', {}, when(acc.createdAt)),
          h('dt', {}, L('Refresh terakhir', 'Last refresh')), h('dd', {}, when(acc.lastRefreshAt)),
          h('dt', {}, L('Token berakhir', 'Token expires')), h('dd', {}, when(acc.expiresAt)),
          acc.subscription?.plan ? [h('dt', {}, L('Langganan', 'Subscription')), h('dd', {}, acc.subscription.plan, acc.subscription.billingPeriod ? ` · ${acc.subscription.billingPeriod}` : '', acc.subscription.origin ? ` · ${acc.subscription.origin}` : '')] : null,
          h('dt', {}, L('Model upstream', 'Upstream models')), h('dd', { class: 'break small' }, (acc.models || []).join(', ') || L('Klik Cek untuk memuat', 'Click Check to load'))),
        usageBlock(acc, { all: true }),
        h('h3', {}, L('Request terbaru', 'Recent requests')), r.requests.length ? requestTable(r.requests, true) : h('p', { class: 'muted small' }, L('Belum ada.', 'None yet.')),
        h('h3', {}, L('Event', 'Events')), r.events.length ? eventTimeline(r.events) : h('p', { class: 'muted small' }, L('Belum ada.', 'None yet.')));
    }).catch((e) => fill(details, h('div', { class: 'notice err' }, h('div', {}, errText(e)))));
    let label = a.label, priority = a.priority || 0;
    return [dialogHead(a.label, a.email, close),
      h('div', { class: 'grid cols-2' },
        field(L('Nama', 'Name'), h('input', { class: 'input', id: 'acc-label', value: label, maxlength: 80, oninput: (e) => { label = e.target.value; } })),
        field(L('Prioritas', 'Priority'), h('input', { class: 'input', id: 'acc-priority', type: 'number', min: -100, max: 100, value: priority, oninput: (e) => { priority = Number(e.target.value); } }), L('Akun prioritas tertinggi dipakai lebih dulu.', 'Highest priority accounts serve first.'))),
      h('div', { class: 'row' }, btn(L('Simpan', 'Save'), async (e) => { await busy(e.currentTarget, () => patchAccount(a, { label: label.trim(), priority: Math.trunc(priority) })); }, { kind: 'primary', size: 'sm' }),
        btn(L('Login ulang', 'Sign in again'), () => { close(); signInDialog(a); }, { size: 'sm' }),
        h('span', { class: 'spacer' }),
        btn(L('Hapus akun', 'Remove account'), () => confirmDialog(L('Hapus akun?', 'Remove account?'), L(`Token "${a.label}" dihapus dari gateway ini. Akun ChatGPT-nya tidak terpengaruh.`, `The tokens for "${a.label}" are deleted from this gateway. The ChatGPT account itself is untouched.`), L('Hapus', 'Remove'), async () => { try { await api(`/accounts/${a.id}`, { method: 'DELETE' }); toast(L('Akun dihapus.', 'Account removed.')); close(); load(true); } catch (e) { toast(errText(e), true); } }), { kind: 'danger', size: 'sm', iconName: 'trash' })),
      details];
  }, { wide: true });
}

// ── request log ───────────────────────────────────────────────────────────
function requestTable(rows, compact = false) {
  const headers = compact
    ? [L('Waktu', 'Time'), 'Status', L('Model', 'Model'), L('Akun', 'Account'), { label: L('Durasi', 'Duration'), num: true }]
    : [L('Waktu', 'Time'), 'Status', 'Route', L('Model', 'Model'), L('Akun', 'Account'), L('Key / klien', 'Key / client'), { label: 'Failover', num: true }, { label: 'TTFB', num: true }, { label: L('Durasi', 'Duration'), num: true }];
  return table(headers, rows.map((r) => ({
    label: `${r.model} ${r.status}`,
    onclick: () => requestDialog(r.id),
    cells: compact
      ? [h('span', { title: r.ts }, clock(r.ts)), statusBadge(r), r.model, h('span', { class: 'truncate' }, r.accountLabel || '—'), ms(r.durationMs)]
      : [h('span', { title: r.ts }, clock(r.ts), h('span', { class: 'sub' }, ago(r.ts))), statusBadge(r), routeLabel(r.route) + (r.stream ? ' · SSE' : ''), r.model, r.accountLabel || '—', h('span', {}, r.keyLabel || '—', h('span', { class: 'sub' }, r.clientIp || '')), num(r.failovers || 0), ms(r.ttfbMs), ms(r.durationMs)],
  })), { caption: L('Log request', 'Request log') });
}
function requestsPage() {
  const f = S.reqFilter;
  const set = (k) => (e) => { f[k] = e.target.value; load(true); };
  let qTimer;
  const filters = h('div', { class: 'card' }, h('div', { class: 'grid', style: { 'grid-template-columns': 'repeat(auto-fit, minmax(180px, 1fr))' } },
    field('Status', h('select', { class: 'select', id: 'rf-status', onchange: set('status') }, [['', L('Semua', 'All')], ['ok', L('Sukses', 'Success')], ['error', 'Error']].map(([v, l]) => h('option', { value: v, selected: f.status === v }, l)))),
    field(L('Akun', 'Account'), h('select', { class: 'select', id: 'rf-account', onchange: set('account') }, h('option', { value: '' }, L('Semua akun', 'All accounts')), (S.accounts || []).map((a) => h('option', { value: a.id, selected: f.account === a.id }, a.label)))),
    field('Model', h('select', { class: 'select', id: 'rf-model', onchange: set('model') }, h('option', { value: '' }, L('Semua model', 'All models')), (S.models || []).map((m) => h('option', { value: m.id, selected: f.model === m.id }, m.id)))),
    field(L('Cari', 'Search'), h('input', { class: 'input', id: 'rf-q', type: 'search', value: f.q, placeholder: L('ID, error, IP…', 'ID, error, IP…'), oninput: (e) => { clearTimeout(qTimer); qTimer = setTimeout(() => { f.q = e.target.value; load(true); }, 300); } }))));
  const running = S.running?.length ? h('section', { class: 'card flush', 'aria-labelledby': 'run-h' }, h('div', { class: 'card-head' }, h('h2', { id: 'run-h' }, L(`Sedang berjalan (${S.running.length})`, `In progress (${S.running.length})`))), requestTable(S.running.map((r) => ({ ...r, state: 'running' })))) : null;
  const list = S.requests || [];
  return h('div', { class: 'stack' }, filters, running,
    h('section', { class: 'card flush', 'aria-labelledby': 'log-h' }, h('div', { class: 'card-head' }, h('h2', { id: 'log-h' }, L(`${list.length} request`, `${list.length} requests`)), h('p', {}, L('Klik baris untuk detail lengkap, termasuk percobaan per akun.', 'Click a row for full details, including per-account attempts.'))),
      S.requests === null ? h('div', { class: 'skeleton', style: { height: '200px', margin: 'var(--space-6)' } }) : list.length ? requestTable(list) : empty(L('Tidak ada request yang cocok', 'No matching requests'), L('Ubah filter atau kirim request dari klien.', 'Change the filters or send a request from a client.'))));
}
function requestDialog(id) {
  openDialog(({ close }) => {
    const body = h('div', { class: 'stack' }, h('div', { class: 'skeleton', style: { height: '160px' } }));
    api(`/requests/${id}`).then(({ request: r }) => {
      fill(body, 
        h('div', { class: 'row' }, statusBadge(r), badge(routeLabel(r.route), 'neutral', true), r.stream ? badge('SSE', 'neutral', true) : null),
        r.errorMessage ? h('div', { class: 'notice err' }, h('div', {}, h('strong', {}, r.errorCode), h('span', { class: 'break' }, r.errorMessage))) : null,
        h('dl', { class: 'kv' },
          h('dt', {}, 'ID'), h('dd', { class: 'mono' }, r.id),
          h('dt', {}, L('Waktu', 'Time')), h('dd', {}, new Date(r.ts).toLocaleString()),
          h('dt', {}, 'Model'), h('dd', {}, `${r.model} → ${r.slug}`),
          h('dt', {}, L('Akun', 'Account')), h('dd', {}, r.accountLabel || '—'),
          h('dt', {}, 'Key'), h('dd', {}, r.keyLabel || '—'),
          h('dt', {}, L('Klien', 'Client')), h('dd', { class: 'break' }, `${r.clientIp || '—'} · ${r.userAgent || '—'}`),
          h('dt', {}, L('Pesan / karakter', 'Messages / chars')), h('dd', {}, `${r.messages ?? '—'} · ${num(r.promptChars)} → ${num(r.completionChars)}`),
          h('dt', {}, L('Token (estimasi)', 'Tokens (estimate)')), h('dd', {}, r.usage ? `${r.usage.prompt_tokens} + ${r.usage.completion_tokens} = ${r.usage.total_tokens}` : '—'),
          h('dt', {}, 'TTFB / ' + L('durasi', 'duration')), h('dd', {}, `${ms(r.ttfbMs)} / ${ms(r.durationMs)}`)),
        h('h3', {}, L('Percobaan', 'Attempts')),
        r.attempts?.length ? h('ol', { class: 'timeline' }, r.attempts.map((a) => h('li', { class: a.outcome === 'ok' ? 'ok' : a.outcome === 'transient' || a.outcome === 'network' ? 'warn' : 'err' },
          h('div', {}, h('strong', {}, a.label || a.accountId), ` · ${a.outcome}${a.code ? ' · ' + a.code : ''}${a.status ? ' · HTTP ' + a.status : ''} · ${ms(a.ms)}`, a.message ? h('div', { class: 'muted break' }, a.message) : null)))) : h('p', { class: 'muted small' }, L('Tidak ada percobaan upstream (ditolak sebelum dikirim).', 'No upstream attempt (rejected before sending).')),
        r.promptPreview ? [h('h3', {}, L('Prompt terakhir', 'Last prompt')), h('pre', { class: 'code', tabindex: '0' }, r.promptPreview)] : null,
        r.replyPreview ? [h('h3', {}, L('Balasan', 'Reply')), h('pre', { class: 'code', tabindex: '0' }, r.replyPreview)] : null,
        !r.promptPreview && !r.replyPreview ? h('p', { class: 'small muted' }, L('Isi prompt/balasan tidak disimpan. Aktifkan "Simpan isi prompt & balasan" di Pengaturan untuk melihatnya.', 'Prompt and reply bodies are not stored. Turn on "Store prompt & reply previews" in Settings to see them.')) : null,
        h('details', {}, h('summary', {}, 'JSON'), codeBlock(JSON.stringify(r, null, 2), 'JSON')));
    }).catch((e) => fill(body, h('div', { class: 'notice err' }, h('div', {}, errText(e)))));
    return [dialogHead(L('Detail request', 'Request details'), null, close), body];
  }, { wide: true });
}
function exportRequests() {
  const blob = new Blob([JSON.stringify(S.requests || [], null, 2)], { type: 'application/json' });
  const a = h('a', { href: URL.createObjectURL(blob), download: `requests-${new Date().toISOString().slice(0, 19)}.json` });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function clearRequests() {
  confirmDialog(L('Hapus log request?', 'Clear the request log?'), L('Semua entri log request dihapus permanen. Statistik akun tetap.', 'All request log entries are deleted for good. Account counters stay.'), L('Hapus log', 'Clear log'), async () => {
    try { await api('/requests', { method: 'DELETE' }); toast(L('Log dihapus.', 'Log cleared.')); await load(true); } catch (e) { toast(errText(e), true); }
  });
}

// ── system log ────────────────────────────────────────────────────────────
function eventTimeline(events) {
  const name = (id) => (S.accounts || []).find((a) => a.id === id)?.label;
  return h('ol', { class: 'timeline' }, events.map((e) => h('li', { class: e.level === 'error' ? 'err' : e.level === 'warn' ? 'warn' : 'ok' },
    h('div', {}, h('div', { class: 'break' }, e.message), h('span', { class: 'muted' }, `${clock(e.ts)} · ${e.kind}${e.accountId ? ' · ' + (name(e.accountId) || e.accountId) : ''}`)))));
}
function eventsPage() {
  const f = S.evFilter;
  let list = S.events || [];
  if (f.q) { const q = f.q.toLowerCase(); list = list.filter((e) => JSON.stringify(e).toLowerCase().includes(q)); }
  const name = (id) => (S.accounts || []).find((a) => a.id === id)?.label || id;
  const tone = { error: 'err', warn: 'warn', info: 'ok' };
  return h('div', { class: 'stack' },
    h('div', { class: 'row between' },
      h('div', { class: 'tabs', role: 'tablist', 'aria-label': L('Filter level', 'Level filter') }, [['', L('Semua', 'All')], ['info', 'Info'], ['warn', L('Peringatan', 'Warning')], ['error', 'Error']].map(([v, l]) => h('button', { role: 'tab', 'aria-selected': String(f.level === v), id: `ev-tab-${v || 'all'}`, onclick: () => { f.level = v; S.events = null; renderMain(); load(true); } }, l))),
      h('div', { style: { 'min-width': '240px' } }, h('label', { class: 'sr-only', for: 'ev-q' }, L('Cari event', 'Search events')), h('input', { class: 'input', id: 'ev-q', type: 'search', value: f.q, placeholder: L('Cari event…', 'Search events…'), oninput: (e) => { f.q = e.target.value; renderMain(); } }))),
    h('section', { class: 'card flush' }, S.events === null ? h('div', { class: 'skeleton', style: { height: '200px', margin: 'var(--space-6)' } })
      : list.length ? table([L('Waktu', 'Time'), 'Level', L('Jenis', 'Kind'), L('Pesan', 'Message'), L('Akun', 'Account')], list.map((e) => [h('span', { title: e.ts }, clock(e.ts), h('span', { class: 'sub' }, ago(e.ts))), badge(e.level, tone[e.level] || ''), h('code', {}, e.kind), h('span', { class: 'break' }, e.message), e.accountId ? name(e.accountId) : '—']), { caption: L('Log sistem', 'System log') })
        : empty(L('Tidak ada event', 'No events'), L('Event muncul saat akun login, token di-refresh, atau terjadi cooldown.', 'Events appear on sign-in, token refresh or cooldown.'))));
}

// ── client setup ──────────────────────────────────────────────────────────
function setupPage() {
  const o = S.overview, base = o.baseUrl, model = o.defaultModel || 'gpt-6.2';
  const key = '$CHATGPT_WEB2API_KEY';
  const snippets = {
    curl: `curl ${base}/chat/completions \\\n  -H "Authorization: Bearer ${key}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"model":"${model}","messages":[{"role":"user","content":"Halo!"}],"stream":true}'`,
    python: `from openai import OpenAI\n\nclient = OpenAI(base_url="${base}", api_key="sk-c2a-…")\nresp = client.chat.completions.create(\n    model="${model}",\n    messages=[{"role": "user", "content": "Halo!"}],\n)\nprint(resp.choices[0].message.content)`,
    node: `import OpenAI from "openai";\n\nconst client = new OpenAI({ baseURL: "${base}", apiKey: process.env.CHATGPT_WEB2API_KEY });\nconst resp = await client.chat.completions.create({\n  model: "${model}",\n  messages: [{ role: "user", content: "Halo!" }],\n});\nconsole.log(resp.choices[0].message.content);`,
    codex: `# ~/.codex/config.toml\nmodel = "${model}"\nmodel_provider = "chatgpt_web2api"\n\n[model_providers.chatgpt_web2api]\nname = "ChatGPT Web2API"\nbase_url = "${base}"\nenv_key = "CHATGPT_WEB2API_KEY"\nwire_api = "responses"`,
    apps: `Provider : OpenAI / OpenAI Compatible\nBase URL : ${base}\nAPI key  : sk-c2a-… (${L('dari halaman API key', 'from the API keys page')})\nModel    : ${model}`,
  };
  const tabs = [['curl', 'cURL'], ['python', 'Python'], ['node', 'Node.js'], ['codex', 'Codex CLI'], ['apps', 'Cherry Studio / Open WebUI / Cline']];
  return h('div', { class: 'stack' },
    h('div', { class: 'grid cols-3' },
      h('section', { class: 'card stat' }, h('div', { class: 'label' }, 'Base URL'), h('div', { class: 'row' }, h('code', { class: 'break', style: { 'font-size': 'var(--font-size-sm)' } }, base), copyButton(base))),
      h('section', { class: 'card stat' }, h('div', { class: 'label' }, 'API key'), h('div', {}, o.requireApiKey ? (o.keyCount ? L(`${o.keyCount} key aktif`, `${o.keyCount} key(s)`) : L('Belum ada key', 'No key yet')) : L('Tidak wajib (nonaktif di Pengaturan)', 'Not required (off in Settings)')), h('a', { class: 'btn sm', href: '#/keys', style: { 'justify-self': 'start' } }, h('span', {}, L('Kelola key', 'Manage keys')))),
      h('section', { class: 'card stat' }, h('div', { class: 'label' }, L('Model default', 'Default model')), h('div', { class: 'row' }, h('code', { style: { 'font-size': 'var(--font-size-sm)' } }, model), copyButton(model)))),
    h('section', { class: 'card', 'aria-labelledby': 'snip-h' },
      h('div', { class: 'card-head' }, h('h2', { id: 'snip-h' }, L('Contoh konfigurasi', 'Configuration snippets'))),
      h('div', { class: 'stack' },
        h('div', { class: 'tabs', role: 'tablist', 'aria-label': L('Klien', 'Client') }, tabs.map(([k, l]) => h('button', { role: 'tab', id: `tab-${k}`, 'aria-selected': String(S.setupTab === k), 'aria-controls': 'snippet-panel', onclick: () => { S.setupTab = k; renderMain(); $(`tab-${k}`)?.focus(); } }, l))),
        h('div', { id: 'snippet-panel', role: 'tabpanel', 'aria-labelledby': `tab-${S.setupTab}` }, codeBlock(snippets[S.setupTab], tabs.find((t) => t[0] === S.setupTab)[1])),
        h('p', { class: 'small muted' }, L('Endpoint: GET /v1/models · POST /v1/chat/completions · POST /v1/responses. Streaming SSE didukung.', 'Endpoints: GET /v1/models · POST /v1/chat/completions · POST /v1/responses. SSE streaming supported.')))),
    h('section', { class: 'card flush', 'aria-labelledby': 'models-h' }, h('div', { class: 'card-head' }, h('h2', { id: 'models-h' }, L('Model', 'Models')), h('p', {}, L('Nama yang dikirim klien → slug ChatGPT.', 'Name sent by clients → ChatGPT slug.'))),
      S.models ? table(['Model', 'Slug', L('Keterangan', 'Description'), ''], S.models.map((m) => [h('code', {}, m.id), h('code', { class: 'muted' }, m.slug), m.description, m.id === model ? badge(L('Default', 'Default'), 'ok') : '']), { caption: L('Model', 'Models') }) : h('div', { class: 'skeleton', style: { height: '200px', margin: 'var(--space-6)' } })));
}

// ── playground ────────────────────────────────────────────────────────────
function playgroundPage() {
  const log = h('div', { class: 'chat-log', id: 'chat-log', role: 'log', 'aria-live': 'polite', 'aria-label': L('Percakapan', 'Conversation') },
    S.chat.length ? S.chat.map((m) => h('div', { class: `msg ${m.role}${m.error ? ' error' : ''}` }, h('div', { class: 'bubble' }, m.content || (m.pending ? '…' : '')), m.meta ? h('div', { class: 'meta' }, m.meta) : null))
      : empty(L('Mulai percakapan', 'Start a conversation'), L('Pesan dikirim lewat pool akun yang sama dengan API dan tercatat di log request.', 'Messages go through the same account pool as the API and appear in the request log.')));
  const input = h('textarea', { class: 'textarea', id: 'pg-input', rows: 3, value: S.pgInput, placeholder: L('Tulis pesan… (Ctrl+Enter untuk kirim)', 'Write a message… (Ctrl+Enter to send)'), oninput: (e) => { S.pgInput = e.target.value; }, onkeydown: (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendChat(); } }, disabled: S.pgBusy });
  return h('div', { class: 'grid', style: { 'grid-template-columns': 'minmax(0, 1fr)' } },
    h('section', { class: 'card' }, h('div', { class: 'grid cols-3' },
      field('Model', h('select', { class: 'select', id: 'pg-model', onchange: (e) => { S.pgModel = e.target.value; } }, (S.models || []).map((m) => h('option', { value: m.id, selected: S.pgModel === m.id }, m.id)))),
      field(L('Akun', 'Account'), h('select', { class: 'select', id: 'pg-account', onchange: (e) => { S.pgAccount = e.target.value; } }, h('option', { value: '' }, L('Otomatis (pool)', 'Automatic (pool)')), (S.accounts || []).map((a) => h('option', { value: a.id, selected: S.pgAccount === a.id }, a.label)))),
      field(L('System prompt (opsional)', 'System prompt (optional)'), h('input', { class: 'input', id: 'pg-system', value: S.pgSystem, oninput: (e) => { S.pgSystem = e.target.value; } })))),
    h('section', { class: 'card stack' }, log,
      h('div', { class: 'stack' }, field(h('span', { class: 'sr-only' }, L('Pesan', 'Message')), input),
        h('div', { class: 'row between' }, btn(L('Bersihkan', 'Clear'), () => { S.chat = []; renderMain(); }, { kind: 'quiet', disabled: S.pgBusy || !S.chat.length }),
          S.pgBusy ? btn(L('Stop', 'Stop'), () => S.pgAbort?.abort(), { iconName: 'stop', id: 'pg-stop' }) : btn(L('Kirim', 'Send'), sendChat, { kind: 'primary', iconName: 'send', id: 'pg-send' })))));
}
async function sendChat() {
  const text = S.pgInput.trim();
  if (!text || S.pgBusy) { if (!text) { $('pg-input')?.setAttribute('aria-invalid', 'true'); $('pg-input')?.focus(); } return; }
  const history = S.chat.filter((m) => !m.error && !m.pending).map((m) => ({ role: m.role, content: m.content }));
  const messages = [...(S.pgSystem.trim() ? [{ role: 'system', content: S.pgSystem.trim() }] : []), ...history, { role: 'user', content: text }];
  S.chat.push({ role: 'user', content: text });
  const reply = { role: 'assistant', content: '', pending: true };
  S.chat.push(reply);
  S.pgInput = ''; S.pgBusy = true; S.pgAbort = new AbortController();
  renderMain(); scrollChat();
  const t0 = performance.now(); let first = null;
  try {
    const res = await api('/playground', { method: 'POST', body: { model: S.pgModel, accountId: S.pgAccount || undefined, messages }, raw: true, signal: S.pgAbort.signal });
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf('\n\n')) >= 0) {
        const block = buf.slice(0, idx); buf = buf.slice(idx + 2);
        const line = block.split('\n').find((l) => l.startsWith('data: '));
        if (!line) continue;
        const data = line.slice(6);
        if (data === '[DONE]') continue;
        try {
          const j = JSON.parse(data);
          if (j.error) throw new ApiError(502, j.error.code, j.error.message);
          const d = j.choices?.[0]?.delta?.content;
          if (d) { if (first === null) first = performance.now(); reply.content += d; const bubbles = document.querySelectorAll('#chat-log .msg.assistant .bubble'); const last = bubbles[bubbles.length - 1]; if (last) last.textContent = reply.content; scrollChat(); }
        } catch (e) { if (e instanceof ApiError) throw e; }
      }
    }
    reply.meta = `${S.pgModel} · TTFB ${ms(Math.round((first ?? performance.now()) - t0))} · ${ms(Math.round(performance.now() - t0))}`;
  } catch (e) {
    if (e.name === 'AbortError') reply.meta = L('Dihentikan.', 'Stopped.');
    else { reply.error = true; reply.content = errText(e); }
  }
  reply.pending = false; S.pgBusy = false; S.pgAbort = null;
  renderMain(); scrollChat(); $('pg-input')?.focus();
}
function scrollChat() { const c = $('chat-log'); if (c) c.scrollTop = c.scrollHeight; }

// ── API keys ──────────────────────────────────────────────────────────────
function keysPage() {
  const keys = S.keys;
  if (keys === null) return h('div', { class: 'skeleton', style: { height: '200px' } });
  return h('div', { class: 'stack' },
    !S.overview.requireApiKey ? h('div', { class: 'notice warn' }, h('div', {}, h('strong', {}, L('API key tidak wajib', 'API key not required')), h('span', { class: 'small' }, L('Siapa pun yang bisa menjangkau port ini dapat memakai akunmu. Aktifkan lagi di Pengaturan.', 'Anyone who can reach this port can use your accounts. Turn it back on in Settings.')))) : null,
    h('section', { class: 'card flush' }, keys.length ? table([L('Nama', 'Name'), 'Key', 'Status', L('Dibuat', 'Created'), L('Terakhir dipakai', 'Last used'), { label: 'Request', num: true }, ''],
      keys.map((k) => [h('strong', {}, k.label), h('code', {}, `${k.prefix}…${k.suffix}`),
        toggle(k.enabled ? L('Aktif', 'Active') : L('Nonaktif', 'Disabled'), k.enabled, async (v, el) => { try { await api(`/keys/${k.id}`, { method: 'PATCH', body: { enabled: v } }); toast(L('Key diperbarui.', 'Key updated.')); load(true); } catch (e) { el.checked = !v; toast(errText(e), true); } }),
        when(k.createdAt), when(k.lastUsedAt), num(k.requests || 0),
        btn('', () => confirmDialog(L('Cabut key?', 'Revoke key?'), L(`Klien yang memakai "${k.label}" langsung ditolak. Tidak bisa dibatalkan.`, `Clients using "${k.label}" are rejected immediately. This cannot be undone.`), L('Cabut key', 'Revoke key'), async () => { try { await api(`/keys/${k.id}`, { method: 'DELETE' }); toast(L('Key dicabut.', 'Key revoked.')); await load(true); } catch (e) { toast(errText(e), true); } }), { iconName: 'trash', kind: 'quiet', size: 'sm', label: L(`Cabut ${k.label}`, `Revoke ${k.label}`) })]), { caption: L('API key', 'API keys') })
      : empty(L('Belum ada API key', 'No API keys yet'), L('Buat key lalu pakai di klien sebagai Bearer token.', 'Create a key, then use it in clients as a Bearer token.'), btn(L('Buat key', 'Create key'), createKeyDialog, { kind: 'primary', iconName: 'plus' }))));
}
function createKeyDialog() {
  let label = '', created = null, error = null;
  openDialog(({ close, paint }) => {
    if (created) return [dialogHead(L('Key dibuat', 'Key created'), null, close),
      h('div', { class: 'notice warn' }, h('div', {}, h('strong', {}, L('Simpan sekarang', 'Save it now')), h('span', { class: 'small' }, L('Key hanya ditampilkan sekali. Gateway hanya menyimpan hash-nya.', 'The key is shown once. The gateway keeps only its hash.')))),
      h('div', { class: 'secret', id: 'new-key', tabindex: '0' }, created.key),
      h('div', { class: 'dialog-foot' }, copyButton(created.key, L('Salin key', 'Copy key')), btn(L('Selesai', 'Done'), close, { kind: 'primary' }))];
    const submit = async (b) => busy(b, async () => {
      try { created = await api('/keys', { method: 'POST', body: { label } }); paint(); $('new-key')?.focus(); load(true); }
      catch (e) { error = e; paint(); }
    });
    return [dialogHead(L('Buat API key', 'Create API key'), L('Satu key per klien memudahkan audit dan pencabutan.', 'One key per client makes auditing and revoking easy.'), close),
      field(L('Nama key', 'Key name'), h('input', { class: 'input', id: 'key-label', maxlength: 80, value: label, placeholder: L('mis. Cherry Studio laptop', 'e.g. Cherry Studio laptop'), oninput: (e) => { label = e.target.value; }, onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); submit($('key-create')); } } }), null, error ? errText(error) : null),
      h('div', { class: 'dialog-foot' }, btn(L('Batal', 'Cancel'), close), btn(L('Buat key', 'Create key'), (e) => submit(e.currentTarget), { kind: 'primary', id: 'key-create' }))];
  });
  setTimeout(() => $('key-label')?.focus(), 30);
}

// ── settings ──────────────────────────────────────────────────────────────
function settingsPage() {
  if (!S.draft) return h('div', { class: 'skeleton', style: { height: '300px' } });
  const d = S.draft, orig = S.settings, meta = orig._meta || {};
  const dirty = () => Object.keys(d).some((k) => k !== '_meta' && JSON.stringify(d[k]) !== JSON.stringify(orig[k]));
  const numField = (key, label, hint, min, max) => field(label, h('input', { class: 'input', id: `s-${key}`, type: 'number', min, max, value: d[key], inputmode: 'numeric', oninput: (e) => { d[key] = e.target.value === '' ? '' : Number(e.target.value); syncSave(); } }), hint);
  const textField = (key, label, hint, ph) => field(label, h('input', { class: 'input', id: `s-${key}`, value: d[key] ?? '', placeholder: ph, oninput: (e) => { d[key] = e.target.value; syncSave(); } }), hint);
  const selectField = (key, label, opts, hint) => field(label, h('select', { class: 'select', id: `s-${key}`, onchange: (e) => { d[key] = e.target.value; syncSave(); } }, opts.map(([v, l]) => h('option', { value: v, selected: String(d[key]) === String(v) }, l))), hint);
  const boolField = (key, label, hint) => h('div', { class: 'field' }, toggle(label, d[key], (v) => { d[key] = v; syncSave(); }, { describedby: hint ? `s-${key}-hint` : null }), hint ? h('div', { class: 'hint', id: `s-${key}-hint` }, hint) : null);
  const section = (id, title, desc, ...fields) => h('section', { class: 'card', 'aria-labelledby': id }, h('div', { class: 'card-head' }, h('div', {}, h('h2', { id }, title), desc ? h('p', {}, desc) : null)), h('div', { class: 'grid cols-2' }, fields));
  const saveBtn = btn(L('Simpan perubahan', 'Save changes'), saveSettings, { kind: 'primary', id: 'save-settings', disabled: !dirty() });
  const resetBtn = btn(L('Batalkan', 'Discard'), () => { S.draft = structuredClone(S.settings); renderMain(); }, { id: 'reset-settings', disabled: !dirty() });
  function syncSave() { const x = dirty(); saveBtn.disabled = !x; resetBtn.disabled = !x; }
  const modelOpts = (S.models || []).map((m) => [m.id, m.id]);
  if (d.defaultModel && !modelOpts.some((o) => o[0] === d.defaultModel)) modelOpts.unshift([d.defaultModel, d.defaultModel]);
  return h('div', { class: 'stack' },
    h('div', { class: 'card row between', style: { position: 'sticky', top: 'var(--space-2)', 'z-index': 5 } }, h('span', { class: 'small muted' }, L('Perubahan berlaku untuk request berikutnya tanpa restart.', 'Changes apply to the next request, no restart needed.')), h('div', { class: 'row' }, resetBtn, saveBtn)),
    section('set-routing', L('Routing & failover', 'Routing & failover'), L('Cara memilih akun dan menangani kegagalan.', 'How accounts are picked and failures handled.'),
      selectField('routingStrategy', L('Strategi', 'Strategy'), [['round_robin', 'Round robin'], ['least_used', L('Paling sedikit dipakai', 'Least used')], ['fill_first', L('Isi berurutan', 'Fill first')]], L('Round robin membagi rata; fill first menghabiskan akun pertama dulu.', 'Round robin spreads evenly; fill first drains the first account first.')),
      numField('maxFailover', L('Maks akun failover', 'Max failover accounts'), L('Akun lain yang dicoba setelah gagal (0 = tanpa failover).', 'Other accounts tried after a failure (0 = no failover).'), 0, 20),
      numField('retryAttempts', L('Percobaan per akun', 'Attempts per account'), L('Untuk error sementara (5xx, jaringan).', 'For transient errors (5xx, network).'), 1, 10),
      numField('retryDelaySec', L('Jeda retry (detik)', 'Retry delay (s)'), null, 0, 60),
      numField('maxConcurrent', L('Maks request bersamaan', 'Max concurrent requests'), L('Batas seluruh gateway.', 'Gateway-wide limit.'), 1, 512),
      numField('maxConcurrentPerAccount', L('Maks bersamaan per akun', 'Max concurrent per account'), null, 1, 32)),
    section('set-cool', 'Cooldown', L('Akun diistirahatkan setelah error ini.', 'Accounts rest after these errors.'),
      numField('rateLimitCooldownSec', L('Rate limit 429 (detik)', 'Rate limit 429 (s)'), null, 0, 86400),
      numField('blockedCooldownSec', L('Diblokir 403 (detik)', 'Blocked 403 (s)'), null, 0, 86400),
      numField('transientCooldownSec', L('Error sementara (detik)', 'Transient errors (s)'), null, 0, 3600)),
    section('set-token', L('Token', 'Tokens'), L('Akun login browser memakai refresh token OAuth.', 'Browser sign-in accounts use an OAuth refresh token.'),
      boolField('autoRefresh', L('Refresh otomatis', 'Automatic refresh'), L('Dicek tiap 5 menit.', 'Checked every 5 minutes.')),
      numField('usageRefreshSec', L('Interval cek usage (detik)', 'Usage check interval (s)'), L('Sisa usage dan billing dicek di latar belakang. 0 = mati.', 'Remaining usage and billing are polled in the background. 0 = off.'), 0, 86400),
      numField('refreshBeforeSec', L('Refresh sebelum berakhir (detik)', 'Refresh before expiry (s)'), L('86400 = 1 hari sebelum kedaluwarsa.', '86400 = one day before expiry.'), 300, 864000),
      selectField('oauthCallbackHost', L('Bind listener callback', 'Callback listener bind'), [['127.0.0.1', '127.0.0.1 (' + L('lokal', 'local') + ')'], ['0.0.0.0', '0.0.0.0 (' + L('semua interface', 'all interfaces') + ')']], L('Port callback OpenAI tetap localhost:1455.', 'OpenAI redirects to localhost:1455.')),
      numField('oauthCallbackPort', L('Port listener callback', 'Callback listener port'), L('Ubah hanya bila port 1455 dipetakan ulang (mis. Docker).', 'Change only when 1455 is remapped (e.g. Docker).'), 1, 65535)),
    section('set-up', 'Upstream (chatgpt.com)', null,
      selectField('defaultModel', L('Model default', 'Default model'), modelOpts, L('Dipakai bila klien tidak mengirim model.', 'Used when a client sends no model.')),
      textField('extraModels', L('Slug model tambahan', 'Extra model slugs'), L('Pisahkan dengan koma. Untuk model baru yang belum ada di katalog.', 'Comma separated. For new models not in the catalog yet.'), 'gpt-7, o5'),
      textField('proxy', 'Proxy', L('Kosong = langsung. Contoh socks5://127.0.0.1:40000', 'Empty = direct. Example socks5://127.0.0.1:40000'), 'socks5://127.0.0.1:40000'),
      textField('impersonate', L('Fingerprint browser', 'Browser fingerprint'), L('Target impersonate curl_cffi.', 'curl_cffi impersonation target.'), 'safari15_3'),
      numField('requestTimeoutSec', L('Timeout request (detik)', 'Request timeout (s)'), null, 10, 900),
      selectField('fileMode', L('Mode lampiran', 'Attachment mode'), [['parse', L('Parse lokal jadi teks', 'Parse locally to text')], ['upload', L('Upload ke ChatGPT', 'Upload to ChatGPT')]]),
      boolField('historyDisabled', L('Jangan simpan ke riwayat akun', 'Keep out of account history')),
      boolField('allowRemoteFiles', L('Izinkan URL lampiran remote', 'Allow remote attachment URLs'), L('Matikan agar gateway tidak mengunduh URL dari klien.', 'Turn off so the gateway never fetches client URLs.'))),
    section('set-log', 'Log', null,
      boolField('logBodies', L('Simpan isi prompt & balasan', 'Store prompt & reply previews'), L('Potongan 2–4 ribu karakter disimpan di data/requests.jsonl. Matikan untuk privasi.', 'Up to 2–4k characters are kept in data/requests.jsonl. Leave off for privacy.')),
      numField('logRetention', L('Jumlah entri log disimpan', 'Log entries kept'), null, 100, 20000)),
    section('set-sec', L('Keamanan API', 'API security'), null,
      boolField('requireApiKey', L('Wajib API key untuk /v1', 'Require an API key for /v1'), L('Jangan matikan bila port bisa diakses dari jaringan.', 'Keep on when the port is reachable from a network.'))),
    passwordCard(meta));
  async function saveSettings(e) {
    const patch = {};
    for (const k of Object.keys(d)) {
      if (k === '_meta' || JSON.stringify(d[k]) === JSON.stringify(orig[k])) continue;
      patch[k] = k === 'extraModels' ? String(d[k] || '').split(',').map((x) => x.trim()).filter(Boolean) : d[k];
    }
    await busy(e.currentTarget, async () => {
      try { S.settings = await api('/settings', { method: 'PATCH', body: patch }); S.draft = structuredClone(S.settings); toast(L('Pengaturan disimpan.', 'Settings saved.')); renderMain(); load(true); }
      catch (err) { toast(errText(err), true); }
    });
  }
}
function passwordCard(meta) {
  if (meta.passwordFromEnv) return h('section', { class: 'card' }, h('h2', {}, L('Password admin', 'Admin password')), h('p', { class: 'small muted' }, L('Diatur lewat env GATEWAY_ADMIN_PASSWORD. Ubah di sana lalu restart.', 'Set by GATEWAY_ADMIN_PASSWORD. Change it there and restart.')));
  const has = meta.passwordSet;
  const cur = h('input', { class: 'input', type: 'password', id: 'pw-current', autocomplete: 'current-password' });
  const nw = h('input', { class: 'input', type: 'password', id: 'pw-new', autocomplete: 'new-password', minlength: 12 });
  const cf = h('input', { class: 'input', type: 'password', id: 'pw-confirm', autocomplete: 'new-password' });
  const err = h('div', { role: 'alert' });
  const submit = btn(has ? L('Ganti password', 'Change password') : L('Set password', 'Set password'), null, { kind: 'primary', type: 'submit', id: 'pw-save' });
  return h('section', { class: 'card', 'aria-labelledby': 'pw-h' }, h('div', { class: 'card-head' }, h('div', {}, h('h2', { id: 'pw-h' }, L('Password admin', 'Admin password')), h('p', {}, has ? L('Semua sesi lain keluar setelah password diganti.', 'All other sessions sign out after a change.') : L('Wajib untuk membuka dashboard dari jaringan. Minimal 12 karakter.', 'Required to open the console over a network. At least 12 characters.')))),
    h('form', { class: 'grid cols-2', onsubmit: async (e) => {
      e.preventDefault(); fill(err);
      [nw, cf, cur].forEach((x) => x.removeAttribute('aria-invalid'));
      if (nw.value.length < 12) { nw.setAttribute('aria-invalid', 'true'); fill(err, h('p', { class: 'error-text' }, L('Password minimal 12 karakter.', 'Password must be at least 12 characters.'))); nw.focus(); return; }
      if (nw.value !== cf.value) { cf.setAttribute('aria-invalid', 'true'); fill(err, h('p', { class: 'error-text' }, L('Konfirmasi tidak sama.', 'Confirmation does not match.'))); cf.focus(); return; }
      await busy(submit, async () => {
        try { const r = await api('/password', { method: 'POST', body: { password: nw.value, currentPassword: has ? cur.value : undefined } }); Object.assign(S, { csrf: r.csrf, authRequired: true }); toast(L('Password disimpan.', 'Password saved.')); S.settings = null; S.draft = null; load(); }
        catch (x) { if (x.code === 'WRONG_PASSWORD') cur.setAttribute('aria-invalid', 'true'); fill(err, h('p', { class: 'error-text' }, errText(x))); }
      });
    } },
      has ? field(L('Password sekarang', 'Current password'), cur) : null,
      field(L('Password baru', 'New password'), nw, L('Minimal 12 karakter.', 'At least 12 characters.')),
      field(L('Ulangi password baru', 'Repeat new password'), cf),
      h('div', { class: 'stack', style: { 'align-self': 'end' } }, err, h('div', {}, submit))));
}

// ── boot ──────────────────────────────────────────────────────────────────
setInterval(() => {
  if (!S.authenticated || !S.live || document.hidden || document.querySelector('dialog[open]')) return;
  if (['overview', 'requests', 'events', 'accounts'].includes(S.route)) {
    const a = document.activeElement;
    if (a && (a.tagName === 'INPUT' || a.tagName === 'SELECT' || a.tagName === 'TEXTAREA')) return;
    load(true);
  }
}, 5000);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && S.navOpen) { S.navOpen = false; render(); } });

readRoute();
render();
checkSession().then(() => { render(); if (S.authenticated) load(); });
