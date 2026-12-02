/* AI bao? · lõi giao diện: gọi API, điều hướng, các mẩu giao diện dùng chung.
   Không dùng framework: mỗi màn là một object {load, view, act, enter, leave}; bấm nút gọi act theo data-act. */
'use strict';

const A = '/static/app/';
const App = { me: null, settings: null, screen: null, name: '', hash: '', params: {}, data: null, st: {}, draft: null, timers: [],
  hist: [], booted: false, enterPending: false, enterDir: 'first', enterAt: 0, tapSel: null, tapKey: null, tapAt: 0 };
const S = {}; // các màn, đăng ký ở các file khác

// ---------- tiện ích ----------
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = (n) => (Number(n) || 0).toLocaleString('vi-VN') + 'đ';
const plainMoney = (n) => (Number(n) || 0).toLocaleString('vi-VN');
const dm = (ts) => (ts ? `${ts.slice(8, 10)}/${ts.slice(5, 7)}` : '');
const pick = (arr, n) => arr.filter(Boolean).slice(0, n);
const go = (hash) => { if (location.hash === hash) route(); else location.hash = hash; };
const STK = { lennao: 'st-lennao.png', do: 'st-do.png', '100': 'st-100.png', chaytui: 'st-chaytui.png', gucroi: 'st-gucroi.png', tang2: 'st-tang2.png', dangnghe: 'st-dangnghe.png' };
const stk = (k) => A + 'img/' + (STK[k] || STK.lennao);
const STK_NAME = { lennao: 'Lên nào!', do: 'Dô!', '100': '100%!', chaytui: 'Cháy túi!', gucroi: 'Gục rồi...', tang2: 'Tăng 2 đê!', dangnghe: 'Đang nghe' };
const AV = { N: '#FFC530', M: '#9CC8FF', L: '#FFB3C7', H: '#FFD9A8', T: '#A8E6C9', V: '#FFE7A1', K: '#CDEFE0', P: '#FFD9A8', 'Đ': '#9CC8FF', D: '#9CC8FF' };
const PALETTE = ['#FFC530', '#9CC8FF', '#FFB3C7', '#FFD9A8', '#A8E6C9', '#FFE7A1', '#CDEFE0'];
const initial = (name) => (String(name || '?').trim()[0] || '?').toUpperCase();
const avColor = (name) => { const i = initial(name); if (AV[i]) return AV[i]; let h = 0; for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return PALETTE[h % PALETTE.length]; };
const av = (name, cls = '') => `<span class="av ${cls}" style="background:${avColor(name)}" aria-hidden="true">${esc(initial(name))}</span>`;
const plural = (n, w) => `${n} ${w}`;

// ---------- biểu tượng (nét vẽ, theo mockup) ----------
const I = {
  back: '<path d="M15 5l-7 7 7 7"/>', down: '<path d="M6 9l6 6 6-6"/>', up: '<path d="M6 15l6-6 6 6"/>', right: '<path d="M9 5l7 7-7 7"/>',
  home: '<path d="M4 11l8-7 8 7v9H4z"/><path d="M10 20v-5h4v5"/>',
  group: '<circle cx="9" cy="8" r="3.5"/><path d="M3 19a6 6 0 0 1 12 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M21 19a6 6 0 0 0-3-5.2"/>',
  chart: '<path d="M5 20V11M12 20V4M19 20v-7"/>', user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  camera: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>', check: '<path d="M5 12.5l4.5 4.5L19 7"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>',
  redo: '<path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20 4v5h-5"/>', pen: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13 7l4 4"/>',
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeoff: '<path d="M3 3l18 18"/><path d="M10.6 5.1A10.4 10.4 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.2 4.2M6.6 6.6C3.9 8.4 2 12 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5-1.4"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 21h4"/>', flash: '<path d="M13 3L5 13h6l-1 8 8-10h-6z"/>',
  image: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-8 8"/>',
  qr: '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4z"/><path d="M14 14h2v2h-2zM18 14h2v2h-2zM14 18h2v2h-2zM18 18h2v2h-2z"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/>',
  wallet: '<path d="M4 7h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4z"/><path d="M4 7V6a2 2 0 0 1 2-2h10v3"/><circle cx="16" cy="13.5" r="1.5"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
  share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"/>',
  keyboard: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  ledger: '<path d="M6 3h11a2 2 0 0 1 2 2v16H8a2 2 0 0 1-2-2z"/><path d="M6 17h13"/><path d="M10 9l2 2 4-4"/>',
  clock: '<path d="M7 3h10M7 21h10M8 3c0 5 8 6 8 9s-8 4-8 9M16 3c0 5-8 6-8 9s8 4 8 9"/>',
  more: '<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>', logout: '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11"/>',
};
const ico = (k, size = 22, sw = 2.5) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${I[k] || ''}</svg>`;

// ---------- gọi API ----------
async function api(path, opts = {}) {
  const o = { credentials: 'same-origin', headers: {}, ...opts };
  if (o.json !== undefined) { o.body = JSON.stringify(o.json); o.headers['Content-Type'] = 'application/json'; delete o.json; }
  if (o.body && !o.method) o.method = 'POST';
  const r = await fetch(path, o);
  let j = null;
  try { j = await r.json(); } catch (e) { /* không phải JSON */ }
  if (r.status === 401 && !path.startsWith('/api/auth')) { App.me = null; go('#/dang-nhap'); throw new Error('Bạn cần đăng nhập lại'); }
  if (!r.ok) {
    const d = j && j.detail;
    throw new Error(typeof d === 'string' ? d : (Array.isArray(d) ? 'Dữ liệu chưa đúng, kiểm tra lại giúp mình' : 'Có lỗi xảy ra (' + r.status + ')'));
  }
  return j;
}
const post = (path, json) => api(path, { method: 'POST', json: json || {} });
const put = (path, json) => api(path, { method: 'PUT', json: json || {} });

// ---------- lớp phủ: thông báo nhỏ, màn chờ, bảng trượt ----------
let toastTimer = null;
function toast(msg, err = false) {
  let t = $('#toast');
  if (!t) { t = document.createElement('div'); t.id = 'toast'; t.setAttribute('role', 'status'); document.body.appendChild(t); }
  t.className = 'toast' + (err ? ' err' : '');
  t.innerHTML = `<span class="ti">${ico(err ? 'x' : 'check', 13, 3.4)}</span><span>${esc(msg)}</span>`;
  t.hidden = false;
  t.style.animation = 'none'; void t.offsetWidth; t.style.animation = '';
  if (err) haptic([20, 50, 20]);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.classList.add('out'); toastTimer = setTimeout(() => { t.hidden = true; }, 220); }, err ? 4200 : 2600);
}
/** Màn chờ: linh vật nhảy (hoặc 'scan' = AI soi bill), các bước chạy dần, mẹo đổi liên tục. */
function busy(on, title = 'Đợi mình xíu', sub = '', sticker = 'dangnghe', steps = null) {
  let b = $('#busy');
  if (!on) {
    busyStop();
    if (b) { b.id = ''; b.classList.add('out'); setTimeout(() => b.remove(), 200); }
    return;
  }
  if (!b) { b = document.createElement('div'); b.id = 'busy'; b.className = 'loading'; document.body.appendChild(b); }
  b.innerHTML = busyMarkup(String(title).replace(/\.+$/, ''), sub, sticker, steps);
  busyStart(b, steps);
}
let sheetAct = {};
function sheet(html, act = {}) {
  closeSheet();
  sheetAct = act;
  const s = document.createElement('div');
  s.id = 'sheet'; s.className = 'scrim';
  s.innerHTML = `<div class="sheet" role="dialog" aria-modal="true">${html}</div>`;
  s.addEventListener('click', (ev) => { if (ev.target === s) closeSheet(); });
  document.body.appendChild(s);
  bindActs(s, () => sheetAct);
  const f = s.querySelector('input,textarea');
  if (f) setTimeout(() => f.focus(), 60);
  return s;
}
function closeSheet() {
  const s = $('#sheet');
  if (s) { s.id = ''; s.classList.add('closing'); setTimeout(() => s.remove(), 230); }
  sheetAct = {};
}
function confirmSheet(title, text, okLabel = 'Đồng ý', danger = false) {
  return new Promise((resolve) => {
    sheet(`<h2>${esc(title)}</h2><p style="margin:0">${esc(text)}</p>
      <div class="row"><button class="btn grow" data-act="no">Thôi</button><button class="btn grow ${danger ? 'red' : 'yellow'}" data-act="ok">${esc(okLabel)}</button></div>`,
    { ok: () => { closeSheet(); resolve(true); }, no: () => { closeSheet(); resolve(false); } });
  });
}

// ---------- mẩu giao diện dùng chung ----------
// Bong bóng "Chia kèo mới" hiện vài giây rồi ẩn, chu kỳ 16 giây. Thanh dưới được vẽ lại mỗi lần đổi màn hay bấm nút,
// nên tính pha theo đồng hồ chung để bong bóng không bật lại từ đầu mỗi lần vẽ.
const TIP_CYCLE = 16000, TIP_T0 = Date.now() + 1200;
function tipDelay() {
  const t = Date.now() - TIP_T0;
  return t < 0 ? -t : -(t % TIP_CYCLE);
}
function nav(on) {
  const it = (k, href, icon, label, sw = 2.3) => `<a href="${href}" class="${on === k ? 'on' : ''}">${ico(icon, 22, sw)}${label}</a>`;
  return `<nav class="nav" aria-label="Điều hướng chính">
    ${it('home', '#/', 'home', 'Trang chủ')}${it('group', '#/nhom', 'group', 'Nhóm')}<span aria-hidden="true"></span>
    ${it('recap', '#/tong-ket', 'chart', 'Tổng kết', 2.5)}${it('me', '#/toi', 'user', 'Tôi')}
    <span class="fab-tip" aria-hidden="true" style="animation-delay:${tipDelay()}ms,0s">Chia kèo mới</span>
    <a href="#/keo/moi/chup" class="fab" aria-label="Chia kèo mới" data-act="newKeo">${ico('camera', 28, 2.3)}</a>
  </nav>`;
}
function topBar(title, back, step = '', extra = '') {
  return `<header class="top">
    ${back ? `<a href="${back}" class="iconbtn" aria-label="Quay lại">${ico('back', 20)}</a>` : ''}
    <h1>${esc(title)}</h1>${step ? `<span class="step">${esc(step)}</span>` : ''}${extra}
  </header>`;
}
const bubble = (html, cls = '') => `<div class="bubble ${cls}"><img src="${A}img/logo.png" alt="Trợ lý AI bao?"><div>${html}</div></div>`;
const zigzag = () => `<svg class="zigzag" viewBox="0 0 350 14" preserveAspectRatio="none" aria-hidden="true"><path d="M1.5 0V5L11 13L20.5 5L30 13L39.5 5L49 13L58.5 5L68 13L77.5 5L87 13L96.5 5L106 13L115.5 5L125 13L134.5 5L144 13L153.5 5L163 13L172.5 5L182 13L191.5 5L201 13L210.5 5L220 13L229.5 5L239 13L248.5 5L258 13L267.5 5L277 13L286.5 5L296 13L305.5 5L315 13L324.5 5L334 13L343.5 5L348.5 9V0Z" fill="#fff" stroke="#13203F" stroke-width="3" stroke-linejoin="round"/><rect x="3" y="0" width="344" height="3.5" fill="#fff"/></svg>`;
// chip trạng thái kèo nhìn từ phía mình (server: home.viewer_state): "Cần nhắc 1 người", "Bạn nợ 51.000đ"...
function meChip(s, extra = '') {
  if (!s) return '';
  return `<span class="chip ${s.tone || ''} ${extra}">${esc(s.label)}</span>`;
}
function stateChip(state) {
  if (!state) return '';
  const cls = { received: 'g', claimed_paid: 'y', agreed: 'y', not_opened: 'r', opened: state.days >= 1 ? 'r' : 'y', collecting: 'y', settled: 'g', draft: '', ready: 'b', needs_clarification: 'r' }[state.code] || '';
  return `<span class="chip ${cls}">${esc(state.label)}</span>`;
}
const shortName = (s) => { const t = String(s).replace(/\s*\(.*?\)\s*/g, ' ').trim(); return t.length > 16 ? t.slice(0, 15) + '…' : t; };

// ---------- điều hướng ----------
const ROUTES = [
  ['/', 'home'], ['/cho-thu', 'choThu'], ['/dang-no', 'dangNo'], ['/dang-nhap', 'auth'],
  ['/keo/moi/chup', 'camera'], ['/keo/moi/anh', 'photos'],
  ['/keo/:id/mon', 'items'], ['/keo/:id/nguoi', 'people'], ['/keo/:id/cach-chia', 'voice'],
  ['/keo/:id/chot', 'confirm'], ['/keo/:id/theo-doi', 'track'],
  ['/tong-ket', 'recap'], ['/nhom', 'groups'], ['/nhom/moi', 'newGroup'], ['/nhom/:id', 'group'],
  ['/toi', 'me'], ['/ket-ban/:u', 'addFriend'],
];
function match(path) {
  for (const [pat, name] of ROUTES) {
    const a = pat.split('/'), b = path.split('/');
    if (a.length !== b.length) continue;
    const params = {};
    if (a.every((p, i) => (p.startsWith(':') ? (params[p.slice(1)] = decodeURIComponent(b[i]), true) : p === b[i]))) return [name, params];
  }
  return ['home', {}];
}
let routing = 0;
const TABS = new Set(['home', 'groups', 'recap', 'me']);
const OVERLAYS = new Set(['choThu', 'dangNo']);
/** Hướng chuyển màn: đi sâu thì trượt từ phải, quay lại thì từ trái, đổi tab thì mờ dần, mở danh sách trên trang chủ thì chỉ bung thẻ. */
function navDir(hash, name) {
  const prev = App.name;
  if (!App.booted) { App.hist = [hash]; return 'first'; }
  if (hash === App.hash) return 'still';
  let dir = 'fwd';
  if (App.hist.length > 1 && App.hist[App.hist.length - 2] === hash) { App.hist.pop(); dir = 'back'; } else App.hist.push(hash);
  if (App.hist.length > 40) App.hist.splice(0, App.hist.length - 40);
  if (TABS.has(name) && TABS.has(prev)) dir = 'tab';
  if (name === 'auth' || prev === 'auth') dir = 'tab';
  if ((OVERLAYS.has(name) && prev === 'home') || (name === 'home' && OVERLAYS.has(prev))) dir = OVERLAYS.has(name) ? 'ovl' : 'still';
  return dir;
}
async function route() {
  const ticket = ++routing;
  const hash = location.hash.slice(1) || '/';
  const [path, qs] = hash.split('?');
  const [name, params] = match(path);
  params.q = new URLSearchParams(qs || '');
  const dir = navDir(hash, name);
  if (!App.me && name !== 'auth') {
    try { App.me = await api('/api/me'); } catch (e) { if (ticket === routing) go('#/dang-nhap'); return; }
  }
  if (App.screen && App.screen.leave) App.screen.leave();
  App.timers.forEach(clearInterval); App.timers = [];
  closeSheet();
  const scr = S[name];
  App.screen = scr; App.name = name; App.hash = hash; App.params = params; App.st = {}; App.data = null;
  App.enterPending = true; App.enterDir = dir;
  const root = $('#app');
  // tải nhanh thì giữ màn cũ (không nháy), quá 140ms mới hiện khung xương
  let loaded = false;
  root.classList.add('loading-route');
  if (scr.skeleton !== false && App.booted) setTimeout(() => { if (!loaded && ticket === routing) root.innerHTML = SKELETON; }, 140);
  try {
    App.data = scr.load ? await scr.load(params) : null;
  } catch (e) {
    loaded = true;
    if (ticket !== routing) return;
    root.classList.remove('loading-route');
    root.innerHTML = `<div class="screen">${topBar('Ối, có lỗi', '#/')}<div class="pad stack">${mascot('gucroi', 'width:120px;align-self:center;margin-top:10px')}${bubble(esc(e.message), 'warn')}<a class="btn yellow" href="#/">Về trang chủ</a></div></div>`;
    App.booted = true;
    return;
  }
  loaded = true;
  if (ticket !== routing) return;
  draw();
  window.scrollTo(0, 0);
  if (scr.enter) scr.enter(params);
}
const ENTER_CLS = ['in', 'ovl', 'e-fwd', 'e-back', 'e-tab', 'e-first'];
// ---------- màu thanh trạng thái ----------
// Android tô thanh trạng thái theo <meta name="theme-color">. Lấy đúng màu của phần đang nằm sát mép trên màn hình
// (trang chủ vàng, tab Tôi xanh, theo dõi kèo xanh đậm, các màn nền kem...), cuộn trang thì đổi theo.
// Lớp mờ nửa trong suốt (nền sau bảng trượt) bỏ qua, lấy màu thật bên dưới.
function topColor() {
  const x = Math.round(innerWidth / 2);
  for (const el of document.elementsFromPoint(x, 2)) {
    const m = getComputedStyle(el).backgroundColor.match(/rgba?\(([^)]+)\)/);
    if (!m) continue;
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(parseFloat);
    if (p.length < 4 || p[3] >= 0.95) return `rgb(${Math.round(p[0])}, ${Math.round(p[1])}, ${Math.round(p[2])})`;
  }
  return null;
}
let themeRaf = 0;
function syncTheme() {
  if (themeRaf) return;
  themeRaf = requestAnimationFrame(() => {
    themeRaf = 0;
    const meta = document.querySelector('meta[name="theme-color"]');
    const c = meta && topColor();
    if (c && meta.content !== c) meta.content = c;
  });
}
window.addEventListener('scroll', syncTheme, { passive: true });
function syncThemeSoon() { syncTheme(); setTimeout(syncTheme, 380); setTimeout(syncTheme, 1600); } // chờ hiệu ứng vào màn chạy xong

function draw() {
  const root = $('#app');
  const y = window.scrollY;
  root.classList.remove('loading-route');
  root.innerHTML = App.screen.view(App.data, App.st, App.params);
  const first = root.firstElementChild;
  if (App.enterPending && first && first.childElementCount > 0) {
    // lần vẽ đầu có nội dung của màn mới: chạy hiệu ứng vào màn
    App.enterPending = false; App.booted = true; App.enterAt = Date.now();
    clearTimeout(App.enterT);
    root.classList.remove(...ENTER_CLS);
    if (!reduced() && App.enterDir !== 'still') {
      void root.offsetWidth;
      root.classList.add(App.enterDir === 'ovl' ? 'ovl' : 'in', 'e-' + App.enterDir);
      App.enterT = setTimeout(() => root.classList.remove(...ENTER_CLS), 1500);
    }
    if (App.enterDir !== 'ovl' && App.enterDir !== 'still') enterFx(root);
  } else if (!App.enterPending && Date.now() - App.enterAt > 150) {
    // vẽ lại vì bấm nút, gõ chữ...: không lặp lại hiệu ứng vào màn
    clearTimeout(App.enterT);
    root.classList.remove(...ENTER_CLS);
  } else if (!App.enterPending) countUps(root);
  // nút vừa bấm nảy lên sau khi vẽ lại (ô chọn, công tắc, chip)
  if (App.tapSel && Date.now() - App.tapAt < 1500) {
    try {
      root.querySelectorAll(App.tapSel).forEach((e) => e.classList.add('tapped'));
      if (App.tapKey) root.querySelectorAll(`[data-pop="${CSS.escape(App.tapKey)}"]`).forEach((e) => e.classList.add('pop'));
    } catch (e) { /* bỏ qua */ }
  }
  App.tapSel = null; App.tapKey = null;
  countUps(root, '[data-from]');
  if (App.screen.after) App.screen.after(root);
  window.scrollTo(0, y);
  syncThemeSoon();
}
function every(ms, fn) { App.timers.push(setInterval(fn, ms)); }
// kèo mình tạo: mở đúng bước đang dở (nháp → kiểm tra món, AI cần hỏi lại → nói cách chia, chia xong → chốt, đã gửi → theo dõi)
const ownerStep = (code) => ({ ready: 'chot', needs_clarification: 'cach-chia', collecting: 'theo-doi', settled: 'theo-doi', requested: 'theo-doi' }[code] || 'mon');

// ---------- bấm nút ----------
function bindActs(root, getActs) {
  root.addEventListener('click', async (ev) => {
    const el = ev.target.closest('[data-act]');
    if (!el || !root.contains(el)) return;
    const fn = getActs()[el.dataset.act] || GLOBAL[el.dataset.act];
    if (!fn) return;
    ev.preventDefault();
    if (el.dataset.busy) return;
    if (el.matches('.btn, .fab, .shutter, .roundbtn')) haptic(6);
    App.tapSel = Object.entries(el.dataset).filter(([k]) => k !== 'busy')
      .map(([k, v]) => `[data-${k.replace(/[A-Z]/g, (m) => '-' + m.toLowerCase())}="${CSS.escape(v)}"]`).join('');
    App.tapKey = el.dataset.u || el.dataset.k || null; App.tapAt = Date.now();
    el.dataset.busy = '1';
    try { await fn(el, ev); } catch (e) { busy(false); toast(e.message, true); } finally { delete el.dataset.busy; }
  });
  root.addEventListener('input', (ev) => {
    const el = ev.target.closest('[data-in]');
    if (!el) return;
    const fn = getActs()[el.dataset.in];
    if (fn) fn(el, ev);
  });
  root.addEventListener('change', (ev) => {
    const el = ev.target.closest('[data-change]');
    if (!el) return;
    const fn = getActs()[el.dataset.change];
    if (fn) Promise.resolve(fn(el, ev)).catch((e) => toast(e.message, true));
  });
}
// Nút ← ở màn mở được từ nhiều nơi (theo dõi kèo): quay về đúng màn trước trong app, vd chi tiết nhóm.
// Màn trước là các bước tạo kèo vừa xong, hoặc mở thẳng link (không có màn trước), thì về `fallback`.
const FLOW_STEP = /^\/keo\/(moi\/|[^/]+\/(mon|nguoi|cach-chia|chot))/;
function goBack(fallback = '#/') {
  const prev = App.hist[App.hist.length - 2];
  if (prev && !FLOW_STEP.test(prev)) history.back(); else go(fallback);
}
// ô mật khẩu có nút con mắt hiện/ẩn chữ đã gõ. Đang gõ dở (bàn phím đang mở) thì bấm mắt xong vẫn gõ tiếp được
const pwInput = (id, attrs = '') => `<span class="pwbox"><input class="input" id="${id}" type="password" ${attrs}><button type="button" class="pweye" data-act="eye" aria-label="Hiện mật khẩu" aria-pressed="false" onpointerdown="this.dataset.f = document.activeElement === this.previousElementSibling ? '1' : ''">${ico('eye', 20, 2.3)}</button></span>`;
const GLOBAL = {
  eye: (el) => {
    const inp = el.previousElementSibling, show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    el.setAttribute('aria-pressed', String(show)); el.setAttribute('aria-label', show ? 'Ẩn mật khẩu' : 'Hiện mật khẩu');
    el.innerHTML = ico(show ? 'eyeoff' : 'eye', 20, 2.3);
    if (el.dataset.f) inp.focus({ preventScroll: true });
  },
  newKeo: () => { App.draft = null; go('#/keo/moi/chup'); },
  back: () => history.back(),
  goBack: (el) => goBack(el.dataset.fallback || '#/'),
  close: () => closeSheet(),
};

async function loadMe(force = false) {
  if (force || !App.settings) {
    const p = await api('/api/me/profile');
    App.profile = p; App.settings = p.settings;
  }
  return App.profile;
}
async function shareOrCopy(url, text) {
  if (navigator.share) {
    try { await navigator.share({ title: 'AI bao?', text, url }); return; } catch (e) { if (e.name === 'AbortError') return; }
  }
  await copy(url);
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Đã chép vào bộ nhớ tạm'); }
  catch (e) { sheet(`<h2>Chép link</h2><input class="input" value="${esc(text)}" readonly onfocus="this.select()"><button class="btn" data-act="close">Xong</button>`); }
}

// trang đứng riêng (vd: trang trả tiền /pay/...) đặt window.AIBAO_PAGE để dùng chung tiện ích mà không bật điều hướng của app
window.addEventListener('hashchange', () => { if (!window.AIBAO_PAGE) route(); });
window.addEventListener('DOMContentLoaded', () => {
  if (window.AIBAO_PAGE) { window.AIBAO_PAGE(); return; }
  bindActs($('#app'), () => (App.screen && App.screen.act) || {});
  route();
});
