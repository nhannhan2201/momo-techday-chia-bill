/* Đăng nhập, Trang chủ, danh sách chờ thu / đang nợ, thông báo. */
'use strict';

// ---------- đăng nhập / đăng ký ----------
S.auth = {
  skeleton: false,
  view: (d, st) => `<div class="auth">
    <div class="bgs" aria-hidden="true"><i class="b1"></i><i class="b2"></i><i class="b3"></i><i class="b4"></i><i class="b5"></i></div>
    <div class="col" style="align-items:center;gap:10px;margin-top:10px">
      <img class="logo" src="${A}img/logo.png" alt="Logo AI bao?">
      <div class="d" style="font-size:44px">AI bao?</div>
      <div style="font-weight:700;font-size:17px">AI nấy trả.</div>
    </div>
    <div class="seg" role="tablist">
      <button type="button" class="${st.reg ? '' : 'on'}" data-act="tabLogin">Đăng nhập</button>
      <button type="button" class="${st.reg ? 'on' : ''}" data-act="tabReg">Đăng ký</button>
    </div>
    <form class="stack" data-act="noop" onsubmit="return false">
      <label class="field">Tên đăng nhập<input class="input" id="u" autocomplete="username" autocapitalize="none" placeholder="vd: nam"></label>
      ${st.reg ? `<label class="field">Tên hiển thị<input class="input" id="d" placeholder="vd: Nam"></label>
      <label class="field">Số điện thoại (để bạn bè tìm bạn)<input class="input" id="ph" type="tel" inputmode="tel" placeholder="0909 123 168"></label>` : ''}
      <label class="field">Mật khẩu<input class="input" id="p" type="password" autocomplete="${st.reg ? 'new-password' : 'current-password'}" placeholder="tối thiểu 6 ký tự"></label>
      <button class="btn yellow full shine" data-act="${st.reg ? 'register' : 'login'}">${st.reg ? 'Tạo tài khoản' : 'Vào app'}</button>
    </form>
    ${bubble('Tài khoản dùng thử cho giám khảo: <b>nam</b> / <b>demo123</b>. Có sẵn kèo Lẩu Thái để bấm thử cả luồng.')}
  </div>`,
  act: {
    tabLogin: () => { App.st.reg = false; draw(); },
    tabReg: () => { App.st.reg = true; draw(); },
    login: async () => {
      await post('/api/auth/login', { username: $('#u').value, password: $('#p').value });
      App.me = await api('/api/me'); App.settings = null; go('#/');
    },
    register: async () => {
      await post('/api/auth/register', { username: $('#u').value, display: $('#d').value, password: $('#p').value, phone: $('#ph').value });
      App.me = await api('/api/me'); App.settings = null; go('#/toi');
      toast('Chào bạn mới! Thêm tài khoản nhận tiền ở đây nhé');
    },
  },
};

// ---------- trang chủ ----------
// pháo giấy nhỏ trong thẻ tổng kết (không đè lên khung khác)
const CONFETTI = `<svg class="pop-svg" width="100" height="62" viewBox="0 0 100 64" aria-hidden="true" style="position:absolute;right:12px;top:50%;margin-top:-31px">
  <path d="M62 30q-8-10-18-6" fill="none" stroke="#D9342B" stroke-width="2.5" stroke-linecap="round"/>
  <path d="M66 24q-2-12-14-16" fill="none" stroke="#1F6FE0" stroke-width="2.5" stroke-linecap="round"/>
  <path d="M28 9q3-4 6 0t6 0" fill="none" stroke="#1B2E5E" stroke-width="2" stroke-linecap="round"/>
  <rect class="cf" x="40" y="10" width="7" height="4" rx="1" fill="#1F6FE0" stroke="#13203F" stroke-width="1.5" transform="rotate(-25 43.5 12)"/>
  <rect class="cf" x="22" y="22" width="7" height="4" rx="1" fill="#FFC530" stroke="#13203F" stroke-width="1.5" transform="rotate(30 25.5 24)"/>
  <rect class="cf" x="54" y="4" width="5" height="5" rx="1" fill="#A8E6C9" stroke="#13203F" stroke-width="1.5" transform="rotate(15 56.5 6.5)"/>
  <rect class="cf" x="44" y="34" width="6" height="4" rx="1" fill="#FFFFFF" stroke="#13203F" stroke-width="1.5" transform="rotate(-40 47 36)"/>
  <circle class="cf" cx="50" cy="26" r="3" fill="#FFFFFF" stroke="#13203F" stroke-width="1.5"/><circle class="cf" cx="16" cy="36" r="2.5" fill="#1F6FE0"/>
  <circle class="cf" cx="8" cy="22" r="2.2" fill="#FFC530" stroke="#13203F" stroke-width="1"/><circle class="cf" cx="34" cy="42" r="2" fill="#13203F"/>
  <path class="cf" d="M18 3l1.6 4.4 4.4 1.6-4.4 1.6L18 15l-1.6-4.4L12 9l4.4-1.6z" fill="#FFFFFF" stroke="#13203F" stroke-width="1.5" stroke-linejoin="round"/>
  <g class="cone"><path d="M92 60L64 38Q70 24 84 26Z" fill="#FFC530" stroke="#13203F" stroke-width="2.5" stroke-linejoin="round"/>
  <path d="M78 49L88 43M71 43.5L86 34.5" stroke="#1F6FE0" stroke-width="3" stroke-linecap="round"/>
  <path d="M92 60L64 38Q70 24 84 26Z" fill="none" stroke="#13203F" stroke-width="2.5" stroke-linejoin="round"/></g>
</svg>`;
function recentRow(k) {
  const chip = k.status.code === 'collecting' ? 'y' : k.status.code === 'settled' ? 'g' : '';
  const tint = ['#FFC530', '#9CC8FF', '#FFB3C7', '#A8E6C9', '#FFD9A8'][Math.abs([...k.title].reduce((h, c) => h + c.charCodeAt(0), 0)) % 5];
  const abbr = k.title.split(/\s+/).map((w) => w[0]).join('').slice(0, 2).toUpperCase();
  return `<a href="#" data-act="openKeo" data-id="${k.bill_id}" data-owner="${k.is_owner ? 1 : ''}" data-st="${k.status.code}" class="row" style="padding:9px 0;border-top:2px dashed var(--line);color:inherit;text-decoration:none">
    <span class="tile" style="width:34px;height:34px;border-radius:10px;border-width:2px;font-size:13px;background:${tint}">${esc(abbr)}</span>
    <span class="grow col"><b style="font-size:14px">${esc(k.title)}</b><span class="small muted nowrap">${dm(k.created)} · ${k.is_owner ? 'Bạn trả quán' : 'Bạn được chia'}</span></span>
    <span class="col" style="align-items:flex-end;gap:2px"><span class="money" style="font-size:15px">${k.total != null ? money(k.total) : '—'}</span><span class="chip ${chip}">${esc(k.status.label)}</span></span>
  </a>`;
}
function homeView(d, overlay = '') {
  const h = d.home, me = h.user;
  const rc = h.receivable, py = h.payable;
  const payers = py.payers.length ? `${py.payers.slice(0, 2).join(' và ')}${py.payers.length > 2 ? '...' : ''} đang chờ bạn trả` : 'Bạn không nợ ai, đỉnh!';
  const month = d.recap ? +d.recap.month.slice(5) : new Date().getMonth() + 1;
  return `<div class="screen with-nav">
    <div class="hero">
      <svg width="390" height="262" viewBox="0 0 390 262" aria-hidden="true" style="position:absolute;left:0;top:0;max-width:100%">
        <path class="tw" d="M40 150l4 10 10 4-10 4-4 10-4-10-10-4 10-4z" fill="#fff" stroke="#13203F" stroke-width="2"/>
        <path class="tw" d="M190 40l3 7 7 3-7 3-3 7-3-7-7-3 7-3z" fill="#fff" stroke="#13203F" stroke-width="2"/>
        <circle class="tw" cx="225" cy="190" r="5" fill="#fff" stroke="#13203F" stroke-width="2"/><circle class="tw" cx="30" cy="96" r="4" fill="#13203F"/>
      </svg>
      <div class="row" style="position:relative;z-index:2;justify-content:space-between">
        <a class="brand" href="#/"><img src="${A}img/logo.png" alt=""><span><b>AI</b> bao?</span></a>
        <button class="av" style="width:42px;height:42px;background:#fff;position:relative" data-act="notes" aria-label="Thông báo">${esc(initial(me.display))}
          ${h.unread_notifications ? `<span class="ping" style="position:absolute;top:-6px;right:-6px;min-width:20px;height:20px;border-radius:10px;background:var(--red);color:#fff;border:2px solid var(--ink);font-size:11px;display:flex;align-items:center;justify-content:center;padding:0 4px">${h.unread_notifications}</span>` : ''}</button>
      </div>
      <div style="position:relative;margin-top:18px;max-width:200px">
        <h1 class="d" style="margin:0;font-size:38px">Chào ${esc(me.display)}!</h1>
        <p style="margin:6px 0 0;font-size:15px;font-weight:600;line-height:1.4">Tối nay đi kèo với ai đó?</p>
      </div>
      ${mascot('lennao', 'position:absolute;right:12px;top:58px;width:clamp(118px,37vw,150px);transform:rotate(6deg)', { poke: true })}
    </div>
    <div class="ticket">
      <div class="row" style="justify-content:space-between;padding-left:6px">
        <div class="col" style="gap:2px">
          <span style="font-size:13px;color:#D5DDF0">Bạn đang chờ thu</span>
          <span class="money" style="font-size:32px" data-count="${rc.amount}">${money(rc.amount)}</span>
          <span class="chip big Y" style="align-self:flex-start;margin-top:4px;color:var(--ink)">${rc.bills ? `${rc.bills} kèo · ${rc.people} người chưa trả` : 'Chưa có ai nợ bạn'}</span>
        </div>
        <a href="#/cho-thu" class="roundbtn" aria-label="Xem các kèo đang chờ thu" style="margin-right:4px">${ico('down', 24, 3)}</a>
      </div>
    </div>
    <div class="stack" style="padding:24px 20px 0;gap:18px">
      <div class="card row" id="debtCard" style="padding:10px 14px">
        <span class="tile" style="background:var(--pink)">${ico('wallet', 22, 2.3)}</span>
        <div class="grow col">
          <span style="font-size:11px;font-weight:800;color:var(--red-t);letter-spacing:.05em">BẠN ĐANG NỢ · ${py.bills} KÈO</span>
          <span class="money" style="font-size:25px;line-height:1.1" data-count="${py.amount}" data-delay="260">${money(py.amount)}</span>
          <span class="small muted">${esc(payers)}</span>
        </div>
        <a href="#/dang-no" class="roundbtn" style="width:46px;height:46px;background:var(--pink);margin-right:4px" aria-label="Xem các kèo đang nợ">${ico('down', 24, 3)}</a>
      </div>
      <a href="#/tong-ket" class="card pink row" style="position:relative;height:74px;padding:0 16px;color:var(--ink);text-decoration:none;box-shadow:none">
        <span class="col" style="gap:1px;max-width:236px;position:relative;z-index:1"><span style="font-size:12px;font-weight:700;letter-spacing:.04em">TỔNG KẾT THÁNG ${month}</span>
        <span class="d" style="font-size:17px;line-height:1.15">Nhóm bạn "cháy túi" cỡ nào?</span></span>
        ${CONFETTI}
      </a>
      <div class="card flat" style="padding:12px 14px 4px">
        <div class="row" style="justify-content:space-between;align-items:baseline"><span class="h2">Kèo gần đây</span><a href="#/nhom" class="small" style="font-weight:600;text-decoration:none">Xem nhóm</a></div>
        ${h.recent.length ? h.recent.map(recentRow).join('') : `<div class="empty dash-top">Chưa có kèo nào. Bấm nút máy ảnh để chia kèo đầu tiên!</div>`}
      </div>
    </div>
    ${overlay}
    ${nav('home')}
  </div>`;
}
const homeLoad = async () => {
  const [home, recap] = await Promise.all([api('/api/home'), api('/api/recap').catch(() => null)]);
  return { home, recap };
};
const NOTE_ICON = { request: ['wallet', 'var(--yellow-l)'], reminder: ['bell', 'var(--pink)'], agreed: ['check', 'var(--yellow-l)'], claimed_paid: ['wallet', 'var(--yellow)'], received: ['check', 'var(--mint)'] };
const homeAct = {
  notes: async () => {
    const list = await api('/api/notifications');
    const ids = list.filter((n) => !n.read).map((n) => n.id);
    if (ids.length) post('/api/notifications/read', { ids }).catch(() => {});
    sheet(`<h2>Thông báo</h2>
      ${list.length ? list.map((n) => `<button class="card flat row" style="text-align:left;width:100%" data-act="openNote" data-token="${esc(n.data.token || '')}" data-bill="${esc(n.data.bill_id || '')}" data-kind="${n.kind}">
        <span class="tile" style="width:36px;height:36px;background:${NOTE_ICON[n.kind] ? NOTE_ICON[n.kind][1] : 'var(--yellow-l)'}">${ico(NOTE_ICON[n.kind] ? NOTE_ICON[n.kind][0] : 'wallet', 18, 2.3)}</span>
        <span class="grow col"><b style="font-size:14px">${esc(n.title)}</b><span class="small muted">${esc(n.body)}</span></span>
        ${n.read ? '' : '<span class="chip r">Mới</span>'}</button>`).join('') : '<div class="empty">Chưa có thông báo nào</div>'}
      <button class="btn" data-act="close">Đóng</button>`, {
      openNote: (el) => {
        closeSheet();
        if (el.dataset.token && (el.dataset.kind === 'request' || el.dataset.kind === 'reminder')) location.href = '/pay/' + el.dataset.token;
        else if (el.dataset.bill) go(`#/keo/${el.dataset.bill}/theo-doi`);
      },
    });
    if (App.data.home) { App.data.home.unread_notifications = 0; }
  },
  openKeo: async (el) => {
    const { id, owner, st } = el.dataset;
    if (owner) return go(`#/keo/${id}/${ownerStep(st)}`);
    const mine = (await api('/api/my/requests')).find((r) => r.bill_id === id);
    if (mine) location.href = `/pay/${mine.token}?xem=keo`; // kèo người khác tạo: xem cả kèo, dòng của mình có nút Trả ngay
  },
};
S.home = { load: homeLoad, view: (d) => homeView(d), act: homeAct };

// ---------- danh sách chờ thu (bung từ thẻ chờ thu, phủ lên trang chủ) ----------
S.choThu = {
  load: async () => ({ ...(await homeLoad()), list: await api('/api/home/receivable') }),
  view: (d) => {
    const total = d.list.reduce((s, k) => s + k.remaining, 0);
    const people = d.list.reduce((s, k) => s + k.people.length, 0);
    const card = `<div class="overlay-scrim" data-act="closeOv"></div>
    <div class="overlay-card card navy" id="ov" style="top:216px;padding:14px 16px 16px;z-index:16">
      <div class="row" style="justify-content:space-between">
        <div class="col" style="gap:2px"><span style="font-size:13px;color:#D5DDF0">Bạn đang chờ thu</span><span class="money" style="font-size:32px">${money(total)}</span></div>
        <a href="#/" class="roundbtn" aria-label="Thu gọn danh sách chờ thu">${ico('up', 24, 3)}</a>
      </div>
      <div class="stack" style="margin-top:12px;gap:12px;max-height:calc(100dvh - 330px);overflow:auto;padding-bottom:4px">
        ${d.list.length ? d.list.map((k) => `<div class="card flat" style="color:var(--ink);padding:10px 12px">
          <a href="#/keo/${k.bill_id}/theo-doi" class="row" style="color:inherit;text-decoration:none">
            <span class="grow col"><b class="d" style="font-size:17px">${esc(k.title)} · ${dm(k.created)}</b><span class="small muted">${esc(k.group || 'Bạn bè')} · đã thu ${k.paid_count}/${k.total_count}</span></span>
            <span class="money" style="font-size:18px">${money(k.remaining)}</span>
          </a>
          <div class="row" style="margin:8px 0 4px"><div class="bar grow"><i style="width:${k.progress}%"></i></div><b class="small">${k.progress}%</b></div>
          ${k.people.map((p) => `<div class="row" style="padding:6px 0;border-top:2px dashed var(--line2)">${av(p.member, 'sm')}
            <span class="grow col" style="min-width:0"><b style="font-size:14px">${esc(p.member)} · ${money(p.missing)}</b>${stateChip(p.state).replace('class="chip', 'class="chip sm')}</span>
            <button class="btn xs ${p.can_remind ? 'yellow' : ''}" data-act="remind" data-id="${k.bill_id}" data-m="${esc(p.member)}" ${p.can_remind ? '' : 'disabled'}>${p.can_remind ? 'Nhắc' : 'Đã nhắc'}</button></div>`).join('')}
        </div>`).join('') : '<div class="card flat empty" style="color:var(--muted)">Không ai nợ bạn cả. Ngon!</div>'}
        ${people ? `<button class="btn yellow full" data-act="remindAll">Nhắc khéo cả ${people} người</button>` : ''}
      </div>
    </div>`;
    return homeView(d, card);
  },
  after: () => { const t = $('.ticket'), o = $('#ov'); if (t && o) o.style.top = t.offsetTop + 'px'; },
  act: {
    ...homeAct,
    closeOv: () => go('#/'),
    remind: async (el) => {
      await loadMe();
      const r = await post(`/api/bills/${el.dataset.id}/remind`, { member: el.dataset.m, tone: App.settings.tone || 'khéo' });
      const x = r.results[0];
      toast(x && x.sent ? `Đã nhắc ${el.dataset.m}: "${x.text}"` : 'Vừa nhắc rồi, để lát nữa nhé');
      App.data.list = await api('/api/home/receivable'); draw();
    },
    remindAll: async () => {
      let n = 0;
      for (const k of App.data.list) {
        const r = await post(`/api/bills/${k.bill_id}/remind`, { tone: 'khéo' }); // nút ghi rõ "Nhắc khéo"
        n += r.results.filter((x) => x.sent).length;
      }
      toast(n ? `Đã nhắc khéo ${n} người` : 'Mọi người vừa được nhắc rồi, để lát nữa nhé');
      App.data.list = await api('/api/home/receivable'); draw();
    },
  },
};

// ---------- danh sách đang nợ ----------
S.dangNo = {
  load: async () => ({ ...(await homeLoad()), list: await api('/api/home/payable') }),
  view: (d) => {
    const total = d.list.reduce((s, k) => s + k.missing, 0);
    const card = `<div class="overlay-scrim" data-act="closeOv"></div>
    <div class="overlay-card card" id="ov" style="top:357px;padding:10px 14px 14px;z-index:16">
      <div class="row">
        <span class="tile" style="background:var(--pink)">${ico('wallet', 22, 2.3)}</span>
        <div class="grow col"><span style="font-size:11px;font-weight:800;color:var(--red-t);letter-spacing:.05em">BẠN ĐANG NỢ · ${d.list.length} KÈO</span><span class="money" style="font-size:25px">${money(total)}</span></div>
        <a href="#/" class="roundbtn" style="width:46px;height:46px;background:var(--pink)" aria-label="Thu gọn danh sách đang nợ">${ico('up', 24, 3)}</a>
      </div>
      <div class="stack" style="margin-top:8px;gap:0;max-height:calc(100dvh - 520px);min-height:120px;overflow:auto">
        ${d.list.length ? d.list.map((k) => `<div class="row" style="padding:10px 0;border-top:2px dashed var(--line2)">${av(k.payer, 'sm')}
          <span class="grow col"><b style="font-size:14px">${esc(k.title)} · ${dm(k.created)}</b><span class="small muted">Trả cho ${esc(k.payer)}${k.reminders ? ` · ${esc(k.payer)} đã nhắc ${k.reminders} lần` : ` · nhóm ${k.people_in_bill} người`}</span></span>
          <span class="col" style="align-items:flex-end;gap:4px"><span class="money" style="font-size:16px">${money(k.missing)}</span><a class="btn xs yellow" href="/pay/${k.token}">Trả</a></span></div>`).join('') : '<div class="empty">Bạn không nợ ai cả!</div>'}
      </div>
      ${d.list.length ? `<div style="margin-top:10px">${bubble('Trả sớm cho khỏi bị nhắc lầy nha!')}</div>` : ''}
    </div>`;
    return homeView(d, card);
  },
  after: () => { const t = $('#debtCard'), o = $('#ov'); if (t && o) o.style.top = t.offsetTop + 'px'; },
  act: { ...homeAct, closeOv: () => go('#/') },
};
