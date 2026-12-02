/* AI bao? · chuyển động: linh vật sống, màn chờ, pháo giấy, số tiền chạy, rung nhẹ.
   Chỉ dùng CSS và canvas, không thư viện. Điện thoại bật "giảm chuyển động" thì tắt hết hiệu ứng thừa. */
'use strict';

const RM = window.matchMedia ? matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
const reduced = () => RM.matches;
function haptic(p = 8) { try { if (navigator.vibrate && !reduced()) navigator.vibrate(p); } catch (e) { /* bỏ qua */ } }

// ---------- linh vật ----------
// Mỗi sticker một kiểu cử động riêng (motion.css), cộng thêm vài chi tiết bay quanh: z ngáy, nốt nhạc, mồ hôi, lấp lánh.
const SPARKS = '<i class="fx spark s1"></i><i class="fx spark s2"></i><i class="fx spark s3"></i>';
const MFX = {
  lennao: SPARKS, do: SPARKS, '100': SPARKS, tang2: SPARKS,
  gucroi: '<i class="fx z z1">z</i><i class="fx z z2">z</i><i class="fx z z3">Z</i>',
  dangnghe: '<i class="fx note n1">♪</i><i class="fx note n2">♫</i><i class="fx note n3">♪</i>',
  chaytui: '<i class="fx drop d1"></i><i class="fx drop d2"></i><i class="fx coin"></i>',
};
const MLINES = [
  'Kèo nay ai bao?', 'AI nấy trả nha!', 'Chụp bill đi, mình chia cho!', 'Trả sớm khỏi bị nhắc lầy!',
  'Hôm nay ăn gì đó?', 'Dô! Một hai ba dô!', 'Tăng 2 không?', 'Chia đều hay chia theo món?',
];
/** Linh vật: style đặt vị trí và góc nghiêng cho khung ngoài, hình bên trong tự cử động. */
function mascot(k, style = '', opts = {}) {
  const poke = opts.poke ? ' pokeable" data-act="poke" role="button" tabindex="0" aria-label="Chọc linh vật' : '';
  return `<span class="mascot m-${k}${opts.cls ? ' ' + opts.cls : ''}${poke}" style="${style}"${opts.poke ? '' : ' aria-hidden="true"'}>`
    + `<img class="sticker" src="${stk(k)}" alt="${esc(opts.alt || '')}" draggable="false">${opts.fx === false ? '' : (MFX[k] || '')}</span>`;
}
function pokeMascot(el) {
  if (!el) return;
  el.classList.remove('poked'); void el.offsetWidth; el.classList.add('poked');
  haptic([6, 30, 6]);
  const old = el.querySelector('.m-say'); if (old) old.remove();
  const say = document.createElement('span');
  say.className = 'm-say';
  let line = MLINES[Math.floor(Math.random() * MLINES.length)];
  if (line === el.dataset.last) line = MLINES[(MLINES.indexOf(line) + 1) % MLINES.length];
  el.dataset.last = line; say.textContent = line;
  el.appendChild(say);
  clearTimeout(el._sayT); el._sayT = setTimeout(() => say.remove(), 2200);
  setTimeout(() => el.classList.remove('poked'), 700);
}
GLOBAL.poke = (el) => pokeMascot(el);

// ---------- pháo giấy (canvas, tự dọn sau 3,5 giây) ----------
const CF_COLORS = ['#FFC530', '#1F6FE0', '#D9342B', '#A8E6C9', '#FFB3C7', '#9CC8FF', '#FFFFFF', '#FFD9A8'];
function confetti({ x = 0.5, y = 0.35, n = 90, angle = -90, spread = 70, power = 1 } = {}) {
  if (reduced()) return;
  const c = document.createElement('canvas');
  c.className = 'confetti'; c.setAttribute('aria-hidden', 'true');
  document.body.appendChild(c);
  const dpr = Math.min(2, window.devicePixelRatio || 1), W = innerWidth, H = innerHeight;
  c.width = W * dpr; c.height = H * dpr;
  const g = c.getContext('2d'); g.scale(dpr, dpr);
  const P = Array.from({ length: n }, () => {
    const a = ((angle + (Math.random() - 0.5) * spread) * Math.PI) / 180, v = (7 + Math.random() * 9) * power;
    return { x: x * W, y: y * H, vx: Math.cos(a) * v, vy: Math.sin(a) * v, r: Math.random() * 6.3, vr: (Math.random() - 0.5) * 0.4,
      w: 7 + Math.random() * 6, h: 5 + Math.random() * 4, c: CF_COLORS[(Math.random() * CF_COLORS.length) | 0], round: Math.random() < 0.28, t: Math.random() * 6 };
  });
  const start = performance.now();
  let last = start;
  const frame = (now) => {
    const dt = Math.min(2.2, (now - last) / 16.7); last = now;
    g.clearRect(0, 0, W, H);
    let alive = 0;
    for (const p of P) {
      p.vy += 0.34 * dt; p.vx *= 0.986; p.vy *= 0.986;
      p.x += p.vx * dt + Math.sin(p.t) * 0.6; p.y += p.vy * dt; p.r += p.vr * dt; p.t += 0.12 * dt;
      if (p.y > H + 30) continue;
      alive++;
      const flip = Math.abs(Math.cos(p.t * 1.7)) + 0.15; // giấy lật qua lật lại
      g.save(); g.translate(p.x, p.y); g.rotate(p.r);
      g.fillStyle = p.c; g.strokeStyle = '#13203F'; g.lineWidth = 1.4;
      g.beginPath();
      if (p.round) g.ellipse(0, 0, p.w / 2, (p.w / 2) * flip, 0, 0, Math.PI * 2);
      else g.rect(-p.w / 2, (-p.h / 2) * flip, p.w, p.h * flip);
      g.fill(); g.stroke(); g.restore();
    }
    if (alive && now - start < 3500) requestAnimationFrame(frame); else c.remove();
  };
  requestAnimationFrame(frame);
}
/** Hai ống pháo bắn chéo từ hai góc dưới, kiểu ăn mừng. */
function celebrate(big = true) {
  haptic([12, 40, 18]);
  confetti({ x: 0.04, y: 0.92, angle: -62, spread: 34, n: big ? 70 : 36, power: big ? 1.25 : 1 });
  confetti({ x: 0.96, y: 0.92, angle: -118, spread: 34, n: big ? 70 : 36, power: big ? 1.25 : 1 });
}

// ---------- số tiền chạy từ 0 (hoặc từ số cũ) lên số mới ----------
function countUps(root, sel = '[data-count]') {
  if (reduced()) return;
  root.querySelectorAll(sel).forEach((el) => {
    const to = Number(el.dataset.count), from = Number(el.dataset.from || 0);
    if (!Number.isFinite(to) || to === from) return;
    const fmt = el.dataset.fmt === 'int' ? (v) => Math.round(v).toLocaleString('vi-VN') : (v) => money(Math.round(v));
    const dur = Number(el.dataset.dur || 850), delay = Number(el.dataset.delay || 120);
    el.style.minWidth = el.offsetWidth + 'px'; // giữ bề ngang khỏi giật chữ bên cạnh
    el.textContent = fmt(from);
    const t0 = performance.now() + delay;
    const step = (now) => {
      if (!el.isConnected) return;
      const k = Math.min(1, Math.max(0, (now - t0) / dur)), e = 1 - Math.pow(1 - k, 3);
      el.textContent = fmt(from + (to - from) * e);
      if (k < 1) requestAnimationFrame(step); else { el.textContent = fmt(to); el.style.minWidth = ''; }
    };
    requestAnimationFrame(step);
  });
}

// ---------- khung xương khi đang tải màn ----------
const SKELETON = `<div class="screen skel" aria-busy="true" aria-label="Đang tải">
  <div class="sk-top"><i class="sk sk-c"></i><i class="sk sk-t"></i><i class="sk sk-pill"></i></div>
  <div class="pad stack"><i class="sk sk-bub"></i><i class="sk sk-card"></i><i class="sk sk-card"></i><i class="sk sk-card sk-sm"></i></div>
</div>`;

// ---------- màn chờ AI ----------
const TIPS = [
  'Nói "Huy bao nước" là Huy trả hết phần nước.',
  'Bill dài thì chụp nhiều ảnh, mình tự ghép lại.',
  'Món nào AI chưa chắc sẽ được tô vàng để bạn xem lại.',
  'Bạn bè chưa cài app vẫn trả được qua link.',
  'Tiền về đúng mã là tự đánh dấu đã trả, khỏi gửi ảnh chụp.',
  'Nói "Nam không ăn tôm" là phần tôm chia cho người khác.',
];
const SCANNER = `<div class="scan" aria-hidden="true">
  <svg class="scan-paper" viewBox="0 0 150 196">
    <path d="M6 4h138v176l-11.5 8-11.5-8-11.5 8-11.5-8-11.5 8-11.5-8-11.5 8-11.5-8-11.5 8-11.5-8-11.5 8L6 180z" fill="#fff" stroke="#13203F" stroke-width="4" stroke-linejoin="round"/>
    <rect x="40" y="16" width="70" height="10" rx="5" fill="#13203F"/>
    <g class="rows">
      <g class="sr"><rect x="18" y="42" width="62" height="8" rx="4" fill="#C9CFDC"/><rect x="100" y="42" width="32" height="8" rx="4" fill="#9AA3B8"/></g>
      <g class="sr"><rect x="18" y="62" width="74" height="8" rx="4" fill="#C9CFDC"/><rect x="104" y="62" width="28" height="8" rx="4" fill="#9AA3B8"/></g>
      <g class="sr"><rect x="18" y="82" width="52" height="8" rx="4" fill="#C9CFDC"/><rect x="98" y="82" width="34" height="8" rx="4" fill="#9AA3B8"/></g>
      <g class="sr"><rect x="18" y="102" width="68" height="8" rx="4" fill="#C9CFDC"/><rect x="102" y="102" width="30" height="8" rx="4" fill="#9AA3B8"/></g>
    </g>
    <path d="M18 126h114" stroke="#13203F" stroke-width="2.5" stroke-dasharray="5 5"/>
    <rect x="18" y="138" width="40" height="11" rx="5" fill="#13203F"/><rect x="88" y="136" width="44" height="14" rx="6" fill="#FFC530" stroke="#13203F" stroke-width="2.5"/>
  </svg>
  <i class="beam"></i>
  <svg class="lens" viewBox="0 0 64 64"><circle cx="26" cy="26" r="17" fill="rgba(156,200,255,.35)" stroke="#13203F" stroke-width="5"/><path d="M14 22a12 12 0 0 1 9-9" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round"/><path d="M39 39l15 15" stroke="#13203F" stroke-width="8" stroke-linecap="round"/><path d="M39 39l15 15" stroke="#FFC530" stroke-width="3.5" stroke-linecap="round"/></svg>
  <span class="ticks"><i></i><i></i><i></i><i></i></span>
</div>`;
let busyTimers = [];
function busyMarkup(title, sub, sticker, steps) {
  const art = sticker === 'scan' ? SCANNER : `<div class="ld-mascot"><i class="ld-shadow"></i><div class="ld-bob">${mascot(sticker)}</div></div>`;
  return `<div class="ld-card" role="status" aria-live="polite">
    <div class="ld-stage"><i class="ld-rays"></i>${art}</div>
    <b class="ld-title">${esc(title)}<span class="dots"><i>.</i><i>.</i><i>.</i></span></b>
    ${sub ? `<span class="ld-sub">${esc(sub)}</span>` : ''}
    ${steps && steps.length ? `<ol class="ld-steps">${steps.map((s, i) => `<li class="${i ? '' : 'on'}"><i class="ld-dot"></i>${esc(s)}</li>`).join('')}</ol>` : ''}
    ${steps && steps.length ? `<div class="ld-tip"><b>Mẹo:</b> <span>${esc(TIPS[Math.floor(Math.random() * TIPS.length)])}</span></div>` : ''}
  </div>`;
}
function busyStart(el, steps) {
  busyTimers.forEach(clearTimeout); busyTimers = [];
  if (steps && steps.length > 1) {
    const lis = [...el.querySelectorAll('.ld-steps li')];
    lis.forEach((li, i) => {
      if (i === 0) return;
      busyTimers.push(setTimeout(() => { lis[i - 1].className = 'done'; li.className = 'on'; }, i * 2300));
    });
  }
  const tip = el.querySelector('.ld-tip span');
  if (tip) {
    let k = TIPS.indexOf(tip.textContent);
    const rot = () => {
      tip.classList.add('out');
      busyTimers.push(setTimeout(() => { k = (k + 1) % TIPS.length; tip.textContent = TIPS[k]; tip.classList.remove('out'); }, 220));
      busyTimers.push(setTimeout(rot, 3800));
    };
    busyTimers.push(setTimeout(rot, 3800));
  }
}
function busyStop() { busyTimers.forEach(clearTimeout); busyTimers = []; }

// ---------- hiệu ứng khi vào màn ----------
function enterFx(root) {
  countUps(root);
  root.querySelectorAll('[data-celebrate]').forEach((el) => {
    const kind = el.dataset.celebrate;
    setTimeout(() => {
      if (kind === 'rain') { haptic([8, 30, 8]); confetti({ x: 0.5, y: -0.04, angle: 90, spread: 150, n: 110, power: 0.55 }); }
      else celebrate(kind !== 'small');
    }, Number(el.dataset.celebrateDelay || 350));
  });
}
