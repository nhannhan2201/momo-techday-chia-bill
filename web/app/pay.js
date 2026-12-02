/* Trang người được chia (mở bằng link, không cần đăng nhập, không cần cài app). Dùng chung tiện ích trong core.js. */
'use strict';

const PAY = { token: decodeURIComponent(location.pathname.split('/').filter(Boolean).pop() || ''), d: null, err: null, b: null,
  // 'pay': phần của mình và cách chuyển khoản; 'board': cả kèo, ai trả rồi ai chưa (?xem=keo)
  view: new URLSearchParams(location.search).get('xem') === 'keo' ? 'board' : 'pay',
  stack: [] }; // các trang đã đi qua trong cùng lần mở: ← lùi lại từng bước
const payApi = (suffix = '', method = 'GET') => api(`/api/pay/${encodeURIComponent(PAY.token)}${suffix}`, { method });

// gộp các dòng cùng tỉ lệ: "Lẩu Thái + Ba chỉ bò (chia 5)"
function payLines(detail) {
  if (!detail) return [];
  const groups = new Map();
  for (const l of detail.lines || []) {
    const k = `${l.share_num}/${l.share_den}`;
    if (!groups.has(k)) groups.set(k, { names: [], amount: 0, num: l.share_num, den: l.share_den });
    const g = groups.get(k);
    g.names.push(String(l.name).replace(/\s*\(.*?\)\s*/g, ' ').trim());
    g.amount += l.amount;
  }
  const out = [...groups.values()].map((g) => {
    const names = g.names.length > 2 ? `${g.names[0]} + ${g.names.length - 1} món` : g.names.join(' + ');
    const how = g.den === 1 ? 'bạn bao' : g.num === 1 ? `chia ${g.den}` : `${g.num}/${g.den} phần`;
    return { name: `${names} (${how})`, amount: g.amount };
  });
  if (detail.fees != null) { // bản mới: tách phí, giảm giá, làm tròn
    if (detail.fees) out.push({ name: 'Phí phục vụ + VAT', amount: detail.fees });
    if (detail.discount) out.push({ name: 'Giảm giá', amount: -detail.discount });
    if (detail.rounding) out.push({ name: 'Làm tròn', amount: detail.rounding });
  } else if (detail.extras) out.push({ name: detail.extras > 0 ? 'Phí phục vụ + VAT' : 'Giảm giá', amount: detail.extras });
  return out;
}

function payView() {
  const d = PAY.d;
  if (PAY.err) {
    return `<div class="screen"><div class="payhead" style="padding-bottom:30px">${payBrand()}</div>
      <div class="pad stack" style="margin-top:24px"><div class="empty">${mascot('gucroi')}${esc(PAY.err)}</div>
      <a class="btn yellow" href="/">Mở AI bao?</a></div></div>`;
  }
  if (!d) return `<div class="boot"><img src="${A}img/logo.png" alt=""><span class="boot-dots"><i></i><i></i><i></i></span></div>`;
  const code = d.state.code, done = code === 'received';
  const owed = Math.max(0, d.amount - (d.received || 0));
  const lines = payLines(d.detail);
  return `<div class="screen" style="padding-bottom:40px">
    <div class="payhead" style="${done ? 'background:var(--lgreen)' : ''}">
      ${payBrand()}
      <div style="margin-top:20px;max-width:220px;position:relative;z-index:1">
        <span style="font-size:14px;font-weight:600">${esc(d.payer)} rủ bạn trả phần</span>
        <h1 class="d" style="margin:2px 0 0;font-size:34px;line-height:1">Kèo ${esc(d.title.replace(/^Kèo\s+/i, ''))}</h1>
        <span style="font-size:13px;font-weight:600">${dm(d.created)} · ${d.people_count} người${d.group ? `<br>${esc(d.group)}` : ''}</span>
      </div>
      ${mascot(done ? '100' : 'do', 'position:absolute;right:14px;top:50px;width:clamp(92px,27vw,104px);transform:rotate(7deg)', { poke: true, cls: done ? 'stamp' + (PAY.justPaid ? ' now' : '') : '' })}
    </div>
    <div class="pad" style="margin-top:-46px;position:relative">
      <div class="receipt">
        <div class="row" style="justify-content:space-between;align-items:baseline"><b style="font-size:15px">Phần của ${esc(d.member)}</b>
          <span class="money" style="font-size:32px;color:var(--blue)" data-count="${d.amount}" data-delay="250">${money(d.amount)}</span></div>
        ${lines.map((l) => `<div class="row" style="justify-content:space-between;font-size:14px;padding:7px 0;border-top:2px dashed var(--line2)"><span class="muted">${esc(l.name)}</span><b>${l.amount < 0 ? '−' : ''}${money(Math.abs(l.amount))}</b></div>`).join('')}
        ${d.received && !done ? `<div class="row" style="justify-content:space-between;font-size:14px;padding:7px 0;border-top:2px dashed var(--line2)"><span class="muted">Đã nhận được</span><b style="color:#0F7A43">−${money(d.received)}</b></div>` : ''}
      </div>
      ${zigzag()}
    </div>
    <div class="pad stack" style="margin-top:14px;gap:12px">
      ${done ? `<div class="card mint center" style="box-shadow:none"><b class="d" style="font-size:24px">Đã trả, cảm ơn bạn!</b><div class="small" style="font-weight:600">${esc(d.payer)} đã nhận đủ ${money(d.amount)}. Hẹn kèo sau nha!</div></div>
        <button class="btn blue full shine" data-act="board">${ico('chart', 20, 2.5)}Xem cả kèo: ai trả rồi, ai chưa</button>`
      : code === 'claimed_paid' ? `${bubble(`Bạn đã báo chuyển rồi. Chờ tiền về tài khoản của <b>${esc(d.payer)}</b> là xong, mình sẽ tự cập nhật trang này.`)}
        <button class="btn full" data-act="transfer">${ico('qr', 20, 2.3)}Xem lại thông tin chuyển khoản</button>`
      : `<div class="row" style="gap:10px">
          ${d.agreed ? `<span class="btn grow" style="box-shadow:none;background:var(--mint);font-size:16px">${ico('check', 18, 3)}Đã đồng ý</span>`
            : `<button class="btn grow" style="font-size:clamp(14px,4vw,16px);padding:0 10px" data-act="agree">Đồng ý phần này</button>`}
          <button class="btn blue shine" style="flex:1.3;font-size:17px" data-act="transfer">Chuyển ${money(owed)}</button>
        </div>`}
      ${done ? '' : `<div class="card mint qrbox" style="box-shadow:none;border-width:2.5px;padding:10px 12px">
        <img src="/api/pay/${encodeURIComponent(PAY.token)}/qr.png" alt="Mã VietQR chuyển ${money(owed)} cho ${esc(d.payer)}">
        <div class="col" style="gap:3px"><b class="d" style="font-size:16px">Đang mở trên máy tính?</b>
          <span style="font-size:13px;line-height:1.4">Quét mã bằng app ngân hàng trên điện thoại. Số tiền và nội dung đã điền sẵn.</span></div>
      </div>
      <div class="card flat" style="padding:4px 14px">
        ${payRow('Ngân hàng', esc(d.payee.bank_name))}
        ${payRow('Số tài khoản', esc(d.payee.account_no), d.payee.account_no)}
        ${d.payee.account_name ? payRow('Chủ tài khoản', esc(d.payee.account_name)) : ''}
        ${payRow('Nội dung', `<b style="font-family:var(--display);font-size:17px;letter-spacing:.06em">${esc(d.code)}</b>`, d.code)}
      </div>
      ${bubble('Giữ đúng <b>nội dung chuyển khoản</b> để AI bao? tự nhận ra bạn đã trả, khỏi cần chụp màn hình gửi lại.')}`}
      ${d.demo && !done ? `<button class="btn sm full" style="border-style:dashed;box-shadow:none" data-act="simulate">Giả lập tiền về (chế độ demo cho giám khảo)</button>` : ''}
      ${done ? '' : `<button class="linkbtn" style="align-self:center" data-act="board">${ico('chart', 16, 2.5)} Xem cả kèo: ai đã trả</button>`}
      ${PAY.me ? `<a class="btn full" href="/#/">${ico('home', 20, 2.5)}Về trang chủ AI bao?</a>` : ''}
      <a class="card yellow row" ${PAY.me ? 'hidden' : ''} href="/" style="color:inherit;text-decoration:none;box-shadow:none;border-width:2.5px;margin-top:6px">
        <img src="${A}img/logo.png" alt="" style="width:46px;height:46px;border-radius:14px;border:2.5px solid var(--ink)">
        <span class="grow col"><b class="d" style="font-size:18px">Lần sau tới lượt bạn bao?</b><span class="small" style="font-weight:600;color:var(--on-y)">Chụp bill, nói một câu, AI chia tiền giùm. Mở AI bao?</span></span>${ico('right', 20, 3)}</a>
    </div>
  </div>`;
}
// người đã đăng nhập (mở từ trong app) có nút quay lại; khách mở link thì thấy "Không cần cài app"
const payBrand = () => `<div class="row" style="justify-content:space-between;gap:10px">
  ${PAY.me || PAY.stack.length ? `<button class="iconbtn" data-act="prev" aria-label="Quay lại">${ico('back', 20)}</button>` : ''}
  <a class="brand grow" href="/" style="text-decoration:none;color:inherit" aria-label="Về trang chủ AI bao?"><img src="${A}img/logo.png" alt="" style="width:36px;height:36px;border-radius:11px"><span style="font-size:22px"><b>AI</b> bao?</span></a>
  ${PAY.me ? `<a class="chip big" href="/#/" style="text-decoration:none;color:var(--ink)">${ico('home', 14, 2.5)} Trang chủ</a>` : '<span class="chip big">Không cần cài app</span>'}</div>`;
const payRow = (k, v, copyVal) => `<div class="row" style="padding:9px 0;border-top:2px dashed var(--line2)">
  <span class="small muted" style="width:84px;flex-shrink:0;font-weight:700">${k}</span><span class="grow" style="min-width:0;font-size:14px;font-weight:700;overflow-wrap:anywhere">${v}</span>
  ${copyVal ? `<button class="btn xs" data-act="copy" data-v="${esc(copyVal)}" aria-label="Chép ${k}">${ico('copy', 14, 2.5)} Chép</button>` : ''}</div>`;

function transferSheet() {
  const d = PAY.d, owed = Math.max(0, d.amount - (d.received || 0));
  const qr = `/api/pay/${encodeURIComponent(PAY.token)}/qr.png`;
  sheet(`<h2>Chuyển ${money(owed)} cho ${esc(d.payer)}</h2>
    <div class="card flat stack" style="gap:10px;align-items:center;text-align:center">
      <img src="${qr}" alt="Mã VietQR" style="width:210px;height:210px;border:2.5px solid var(--ink);border-radius:14px;background:#fff">
      <span class="small" style="font-weight:600;line-height:1.5">Lưu ảnh mã này, mở app ngân hàng, chọn <b>Quét mã</b> rồi chọn ảnh vừa lưu.<br>Số tiền và nội dung đã điền sẵn.</span>
      <a class="btn sm yellow" href="${qr}" download="ai-bao-${esc(d.code)}.png">${ico('image', 18, 2.3)}Lưu ảnh mã QR</a>
    </div>
    <div class="card flat" style="padding:4px 14px">
      ${payRow('Ngân hàng', esc(d.payee.bank_name))}
      ${payRow('Số tài khoản', esc(d.payee.account_no), d.payee.account_no)}
      ${d.payee.account_name ? payRow('Chủ tài khoản', esc(d.payee.account_name)) : ''}
      ${payRow('Số tiền', money(owed), String(owed))}
      ${payRow('Nội dung', `<b style="font-family:var(--display);font-size:17px;letter-spacing:.06em">${esc(d.code)}</b>`, d.code)}
    </div>
    ${d.state.code === 'claimed_paid' ? '' : `<button class="btn blue" data-act="claimed">${ico('check', 20, 3)}Mình chuyển xong rồi</button>`}
    <button class="btn" data-act="close">Để sau</button>`, PAY.act);
}

PAY.act = {
  agree: async () => { await payApi('/agree', 'POST'); await payLoad(); toast(`Đã báo ${PAY.d.payer} là bạn đồng ý`); },
  transfer: async () => {
    if (!PAY.d.agreed) { payApi('/agree', 'POST').catch(() => {}); PAY.d.agreed = true; payDraw(); } // bấm chuyển cũng tính là đã đồng ý
    transferSheet();
  },
  claimed: async () => { await payApi('/paid', 'POST'); closeSheet(); await payLoad(); toast(`Đã báo ${PAY.d.payer}. Cảm ơn bạn!`); },
  simulate: async () => {
    busy(true, 'Đang giả lập tiền về', 'Đi qua đúng đường đối soát như webhook ngân hàng', '100');
    const before = PAY.d.state.code;
    try { await payApi('/simulate', 'POST'); await payFetch(); } finally { busy(false); }
    paidNow(before);
  },
  copy: (el) => copy(el.dataset.v),
  board: async () => {
    if (PAY.view !== 'board') PAY.stack.push(PAY.view);
    PAY.view = 'board'; setXem('keo');
    if (!PAY.b) { payDraw(); await boardFetch(); }
    payDraw(true); window.scrollTo(0, 0);
  },
  payView: () => { if (PAY.view !== 'pay') PAY.stack.push(PAY.view); showView('pay'); },
  // ←: lùi về trang trước trong lần mở này (cả kèo ↔ phần của bạn); hết thì về màn trước trong app (vd lịch sử nhóm)
  prev: () => {
    const v = PAY.stack.pop();
    if (v) return showView(v);
    if (PAY.view === 'board' && !PAY.me) return showView('pay'); // khách mở thẳng link cả kèo: về phần của mình
    return PAY.act.back();
  },
  // quay lại màn trước trong app (vd danh sách Đang nợ); mở thẳng link thì về trang chủ
  back: () => {
    const fromApp = document.referrer && new URL(document.referrer).origin === location.origin && !document.referrer.includes('/pay/');
    if (fromApp && history.length > 1) history.back(); else location.href = '/#/';
  },
};

async function payFetch() {
  try { PAY.d = await payApi(); PAY.err = null; } catch (e) { PAY.err = e.message === 'Link không hợp lệ' ? 'Link này không đúng hoặc đã bị xóa. Hỏi lại người tạo kèo nha.' : e.message; }
}
async function payLoad() { await payFetch(); payDraw(); }
// ---------- cả kèo: giống trang theo dõi của người tạo kèo, bỏ phần nhắc nợ; dòng của mình có nút Trả ngay ----------
function boardView() {
  const t = PAY.b;
  if (!t) return `<div class="boot"><img src="${A}img/logo.png" alt=""><span class="boot-dots"><i></i><i></i><i></i></span></div>`;
  const isMe = (x) => x.member === t.me;
  const people = [...t.people].sort((a, b) => isMe(b) - isMe(a) || a.paid - b.paid); // mình trước, người chưa trả trước
  const paid = t.people.filter((x) => x.paid).length;
  const row = (x) => {
    const me = isMe(x);
    const late = !x.paid && (x.state.code === 'not_opened' || x.state.code === 'opened') && x.state.days >= 1;
    const color = x.paid ? '#0F7A43' : late ? '#7A1610' : 'var(--muted)';
    const right = x.paid ? `<span class="tile" style="width:38px;height:38px;border-radius:19px;border-width:2px;background:var(--mint)" aria-label="Đã trả">${ico('check', 18, 3)}</span>`
      : me ? `<button class="btn xs yellow shine" data-act="payView">${x.state.code === 'claimed_paid' ? 'Xem lại' : 'Trả ngay'}</button>`
      : `<span class="tile" style="width:38px;height:38px;border-radius:19px;border-width:2px;background:var(--yellow-l)" aria-label="Chưa trả">${ico('clock', 18, 2.3)}</span>`;
    return `<div class="card flat row" style="padding:10px 12px;border-radius:18px;${me ? 'border-width:3px;border-color:var(--blue)' : ''}">
      ${av(x.member)}<span class="grow col" style="min-width:0"><b style="font-size:15px;overflow-wrap:anywhere">${esc(x.member)}${me ? ' (bạn)' : ''} · <span class="nowrap">${money(x.amount)}</span></b>
      <span style="font-size:12px;font-weight:700;color:${color}">${esc(x.paid ? 'Đã trả' : x.state.label)}</span></span>${right}</div>`;
  };
  return `<div class="screen" style="padding-bottom:40px">
    ${trackBand(t, {
      left: `<button class="iconbtn" data-act="prev" aria-label="Quay lại">${ico('back', 20)}</button>`,
      right: PAY.me ? `<a class="iconbtn" href="/#/" aria-label="Về trang chủ AI bao?">${ico('home', 18, 2.5)}</a>` : '',
      sub: `${dm(t.created)} · Tổng ${money(t.total)} · ${esc(t.payer)} ứng tiền`,
      from: PAY.bFrom,
    })}
    <div class="pad stack" style="margin-top:18px">
      <div class="sec-title"><h2>Cả kèo</h2><span class="small muted">${paid}/${t.people.length} người đã trả</span></div>
      ${people.map(row).join('')}
      ${PAY.me ? `<a class="btn full" href="/#/" style="margin-top:6px">${ico('home', 20, 2.5)}Về trang chủ AI bao?</a>` : `<a class="card yellow row" href="/" style="color:inherit;text-decoration:none;box-shadow:none;border-width:2.5px;margin-top:6px">
        <img src="${A}img/logo.png" alt="" style="width:46px;height:46px;border-radius:14px;border:2.5px solid var(--ink)">
        <span class="grow col"><b class="d" style="font-size:18px">Lần sau tới lượt bạn bao?</b><span class="small" style="font-weight:600;color:var(--on-y)">Chụp bill, nói một câu, AI chia tiền giùm. Mở AI bao?</span></span>${ico('right', 20, 3)}</a>`}
    </div>
  </div>`;
}
async function boardFetch() {
  try { PAY.b = await payApi('/board'); } catch (e) { // không tải được cả kèo: quay về phần của mình
    PAY.b = null; PAY.view = 'pay'; setXem(null);
    if (e.message !== 'Link không hợp lệ') toast(e.message, true);
  }
}
const setXem = (v) => history.replaceState(null, '', location.pathname + (v ? `?xem=${v}` : ''));
async function showView(v) {
  PAY.view = v; setXem(v === 'board' ? 'keo' : null);
  if (v === 'board' && !PAY.b) { payDraw(); await boardFetch(); }
  payDraw(true); window.scrollTo(0, 0);
}

function payDraw(enter = false) {
  const root = $('#app');
  root.innerHTML = PAY.view === 'board' && !PAY.err ? boardView() : payView();
  PAY.bFrom = null;
  if (PAY.d) document.title = `Phần của ${PAY.d.member} · Kèo ${PAY.d.title.replace(/^Kèo\s+/i, '')} · AI bao?`;
  if (enter && !reduced()) {
    // lần đầu hiện trang: các khối trượt vào lần lượt, số tiền chạy
    root.classList.add('in', 'e-first');
    setTimeout(() => root.classList.remove('in', 'e-first'), 1500);
    enterFx(root);
  }
  PAY.justPaid = false;
  syncThemeSoon();
}
/** Vừa trả xong (tiền về hoặc giả lập): đóng dấu 100%, bắn pháo giấy. */
function paidNow(before) {
  const now = PAY.d && PAY.d.state.code;
  PAY.justPaid = now === 'received' && before !== 'received';
  payDraw();
  if (now === 'received' && before !== 'received') { celebrate(true); toast('Tiền về rồi! Cảm ơn bạn'); }
}

window.AIBAO_PAGE = async () => {
  bindActs($('#app'), () => PAY.act);
  payDraw();
  // đã đăng nhập chưa: gọi fetch thẳng (không qua api()) để khách mở link không bị chuyển sang màn đăng nhập
  const me = fetch('/api/me', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  await Promise.all([payFetch(), PAY.view === 'board' ? boardFetch() : null]);
  PAY.me = await me;
  payDraw(true);
  // trang cả kèo tự cập nhật: có người vừa trả thì số chạy và bắn pháo giấy
  setInterval(async () => {
    if (document.hidden || PAY.view !== 'board' || !PAY.b || PAY.b.settled || $('#sheet')) return;
    let b;
    try { b = await payApi('/board'); } catch (e) { return; }
    const old = PAY.b; PAY.b = b;
    if (b.collected > old.collected) {
      PAY.bFrom = { collected: old.collected, remaining: old.remaining };
      payDraw();
      if (b.settled) celebrate(true); else confetti({ x: 0.5, y: 0.22, n: 45, spread: 120, power: 0.75 });
    } else if (JSON.stringify(b.people) !== JSON.stringify(old.people)) payDraw();
  }, 8000);
  // tự cập nhật khi tiền về (webhook ngân hàng đối soát xong)
  setInterval(async () => {
    if (document.hidden || !PAY.d || PAY.d.state.code === 'received' || $('#sheet')) return;
    const before = PAY.d.state.code;
    try { PAY.d = await payApi(); } catch (e) { return; }
    if (PAY.d.state.code !== before) paidNow(before);
  }, 6000);
};
