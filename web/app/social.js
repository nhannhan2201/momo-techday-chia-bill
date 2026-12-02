/* Tab Nhóm (bạn bè, nhóm, lập nhóm, chi tiết nhóm) và tab Tôi. */
'use strict';

const GROUP_ICONS = ['lennao', 'do', 'tang2', 'dangnghe', 'chaytui', '100'];
function myQrSheet() {
  sheet(`<h2>Mã của tôi</h2>
    ${bubble('Bạn bè quét mã này bằng camera điện thoại để kết bạn với bạn trên AI bao?')}
    <img src="/api/me/qr.png?t=${Date.now()}" alt="Mã QR kết bạn của tôi" style="width:240px;height:240px;margin:0 auto;border:3px solid var(--ink);border-radius:18px;background:#fff">
    <div class="center"><b class="d" style="font-size:22px">${esc(App.me.display)}</b><div class="small muted">@${esc(App.me.username)}</div></div>
    <button class="btn yellow" data-act="shareMe">${ico('share', 18, 2.5)}Chia sẻ link kết bạn</button>`, {
    shareMe: () => shareOrCopy(`${location.origin}/#/ket-ban/${App.me.username}`, `Kết bạn với ${App.me.display} trên AI bao? để chia bill cho lẹ:`),
  });
}

// ---------- 8. tab Nhóm ----------
S.groups = {
  load: async () => {
    const [fr, groups] = await Promise.all([api('/api/friends'), api('/api/groups')]);
    const bills = await Promise.all(groups.map((g) => api(`/api/groups/${g.id}/bills`).catch(() => [])));
    return { fr, groups: groups.map((g, i) => ({ ...g, bills: bills[i] })) };
  },
  view: ({ fr, groups }, st) => {
    const month = new Date().toISOString().slice(0, 7);
    // nhóm vừa có kèo mình chờ thu vừa có kèo mình đang nợ thì hiện cả hai
    const chip = (g) => {
      const recv = g.bills.filter((b) => b.is_owner).reduce((s, b) => s + (b.remaining || 0), 0);
      const owe = g.bills.filter((b) => b.mine).reduce((s, b) => s + (b.mine.missing != null ? b.mine.missing : b.mine.status === 'received' ? 0 : b.mine.amount), 0);
      const out = [];
      if (recv) out.push(`<span class="chip y">Chờ thu ${money(recv)}</span>`);
      if (owe) out.push(`<span class="chip r">Bạn nợ ${money(owe)}</span>`);
      return out.join('') || '<span class="chip g">Xong hết rồi</span>';
    };
    const common = (u) => groups.filter((g) => g.members.some((m) => m.username === u)).length;
    return `<div class="screen with-nav">
      <header class="top"><h1 style="font-size:30px">Bạn bè và nhóm</h1><button class="iconbtn sh" style="margin-left:auto" data-act="myQr" aria-label="Mã QR kết bạn của tôi">${ico('qr', 20, 2.3)}</button></header>
      <div class="pad stack">
        <div class="card yellow" style="position:relative;padding:14px">
          ${mascot('do', 'position:absolute;right:2px;top:-14px;width:64px;transform:rotate(8deg)', { fx: false })}
          <b class="d" style="font-size:22px">Kết bạn mới</b>
          <div class="small" style="color:var(--on-y);font-weight:600;margin:2px 0 10px;padding-right:56px">Nhập số điện thoại hoặc tên đăng nhập để tìm bạn trên AI bao?</div>
          <form class="row" style="gap:8px" onsubmit="return false">
            <input class="input grow" id="fq" type="search" inputmode="search" enterkeyhint="search" placeholder="0912 345 678" aria-label="Số điện thoại hoặc tên đăng nhập của bạn bè" value="${esc(st.fq || '')}">
            <button class="btn sm blue" data-act="find" style="height:48px">Tìm</button>
          </form>
          ${st.found ? `<div class="stack" style="gap:8px;margin-top:10px">${st.found.length ? st.found.map((u) => `<div class="card flat row" style="padding:8px 10px">${av(u.display, 'sm')}
            <span class="grow col"><b style="font-size:14px">${esc(u.display)}</b><span class="small muted">${esc(u.phone || '@' + u.username)}</span></span>
            <button class="btn xs yellow" data-act="addFriend" data-u="${u.username}">Kết bạn</button></div>`).join('') : '<div class="small" style="font-weight:700">Không thấy ai. Nhập đủ số điện thoại (10 số) hoặc đúng tên đăng nhập nha. Bạn chưa dùng app thì gửi link kết bạn ở nút mã QR góc trên.</div>'}</div>` : ''}
        </div>
        ${fr.incoming.length ? `<div class="sec-title"><h2>Lời mời kết bạn <span class="chip r">${fr.incoming.length}</span></h2></div>
        <div class="card flat" style="padding:4px 14px">${fr.incoming.map((u, i) => `<div class="row" style="padding:9px 0;${i ? 'border-top:2px dashed var(--line2)' : ''}">${av(u.display)}
          <span class="grow col"><b>${esc(u.display)}</b><span class="small muted">${esc(u.phone || '@' + u.username)}</span></span>
          <button class="btn xs yellow" data-act="accept" data-u="${u.username}">Đồng ý</button>
          <button class="iconbtn sm" data-act="decline" data-u="${u.username}" aria-label="Bỏ qua lời mời của ${esc(u.display)}">${ico('x', 14, 3)}</button></div>`).join('')}</div>` : ''}
        <div class="sec-title"><h2>Nhóm của bạn (${groups.length})</h2><a class="btn xs yellow" href="#/nhom/moi">+ Lập nhóm</a></div>
        ${groups.length ? groups.map((g) => `<a class="card row" href="#/nhom/${g.id}" style="color:inherit;text-decoration:none;padding:10px 12px">
          <span class="tile" style="width:56px;height:56px;border-radius:16px;background:var(--yellow-l)"><img src="${stk(g.icon || 'lennao')}" alt=""></span>
          <span class="grow col"><b class="d" style="font-size:18px">${esc(g.name)}</b><span class="small muted">${g.members.length} người · ${g.bills.filter((b) => b.created.startsWith(month)).length} kèo tháng này</span>
          <span style="margin-top:4px;display:flex;flex-wrap:wrap;gap:4px 6px">${chip(g)}</span></span>${ico('right', 20, 3)}</a>`).join('') : '<div class="card flat empty">Chưa có nhóm nào. Lập nhóm để chia kèo cho nhanh!</div>'}
        <div class="sec-title"><h2>Bạn bè (${fr.friends.length})</h2></div>
        <div class="card flat" style="padding:4px 14px">${fr.friends.length ? fr.friends.map((u, i) => `<div class="row" style="padding:9px 0;${i ? 'border-top:2px dashed var(--line2)' : ''}">${av(u.display)}
          <span class="grow col"><b>${esc(u.display)}</b><span class="small muted">${esc(u.phone || '@' + u.username)} · ${common(u.username)} nhóm chung</span></span>
          <button class="iconbtn sm" data-act="toGroup" data-u="${u.username}" data-d="${esc(u.display)}" aria-label="Thêm ${esc(u.display)} vào nhóm">${ico('plus', 16, 3)}</button></div>`).join('') : '<div class="empty">Chưa có bạn nào</div>'}
          ${fr.outgoing.length ? `<div class="small muted" style="padding:8px 0;border-top:2px dashed var(--line2)">Đang chờ đồng ý: ${fr.outgoing.map((u) => esc(u.display)).join(', ')}</div>` : ''}</div>
      </div>
      ${nav('group')}
    </div>`;
  },
  act: {
    myQr: () => myQrSheet(),
    find: async () => {
      const q = $('#fq').value.trim();
      App.st.fq = q;
      App.st.found = q.length >= 2 ? await api('/api/users/search?q=' + encodeURIComponent(q)) : [];
      draw();
    },
    addFriend: async (el) => {
      const r = await post('/api/friends/request', { username: el.dataset.u });
      toast(r.status === 'accepted' ? 'Hai bạn đã là bạn bè!' : 'Đã gửi lời mời kết bạn');
      App.st.found = null; App.data = await S.groups.load(); draw();
    },
    accept: async (el) => { await post('/api/friends/accept', { username: el.dataset.u }); App.data = await S.groups.load(); draw(); toast('Đã thành bạn bè'); },
    decline: async (el) => { await post('/api/friends/remove', { username: el.dataset.u }); App.data = await S.groups.load(); draw(); },
    toGroup: (el) => {
      const gs = App.data.groups.filter((g) => !g.members.some((m) => m.username === el.dataset.u));
      sheet(`<h2>Thêm ${esc(el.dataset.d)} vào nhóm</h2>
        ${gs.length ? gs.map((g) => `<button class="card flat row" style="width:100%;text-align:left" data-act="addTo" data-g="${g.id}"><span class="tile" style="background:var(--yellow-l)"><img src="${stk(g.icon || 'lennao')}" alt=""></span><b class="grow">${esc(g.name)}</b></button>`).join('') : '<div class="empty">Bạn này đã ở trong mọi nhóm của bạn</div>'}
        <a class="btn yellow" href="#/nhom/moi?u=${el.dataset.u}">+ Lập nhóm mới với ${esc(el.dataset.d)}</a>`, {
        addTo: async (b) => { await post(`/api/groups/${b.dataset.g}/members`, { username: el.dataset.u }); closeSheet(); toast('Đã thêm vào nhóm'); App.data = await S.groups.load(); draw(); },
      });
    },
  },
};

// ---------- 8a. lập nhóm mới ----------
S.newGroup = {
  load: async () => (await api('/api/friends')).friends,
  enter: (p) => { App.st = { icon: 'lennao', sel: new Set(p.q.get('u') ? [p.q.get('u')] : []), remind: true, q: '', name: '' }; draw(); },
  view: (friends, st) => {
    if (!st.sel) return '<div class="screen"></div>';
    const by = Object.fromEntries(friends.map((f) => [f.username, f]));
    const q = st.q.toLowerCase();
    const shown = friends.filter((f) => !q || f.display.toLowerCase().includes(q) || f.username.includes(q));
    return `<div class="screen with-bar">
      ${topBar('Lập nhóm mới', '#/nhom')}
      <div class="pad stack">
        <div class="card flat stack" style="gap:10px">
          <b>Linh vật của nhóm</b>
          <div class="row" style="gap:8px;flex-wrap:wrap">${GROUP_ICONS.map((k) => `<button class="tile" style="width:64px;height:64px;border-radius:16px;${st.icon === k ? 'border-width:3px;box-shadow:0 3px 0 var(--ink);background:var(--yellow)' : 'background:var(--yellow-l)'}" data-act="icon" data-k="${k}" aria-label="Chọn linh vật ${STK_NAME[k]}" aria-pressed="${st.icon === k}"><img src="${stk(k)}" alt=""></button>`).join('')}</div>
          <label class="field">Tên nhóm<input class="input" id="gname" placeholder="Vd: Hội đi Đà Lạt" value="${esc(st.name)}" data-in="nm"></label>
        </div>
        <div class="card flat stack" style="gap:10px">
          <div class="row" style="justify-content:space-between"><b>Thành viên</b><span class="chip y">Đã chọn ${st.sel.size} người + bạn</span></div>
          <div class="row" style="flex-wrap:wrap;gap:6px"><span class="chip big Y">${av(App.me.display, 'xs')} Bạn</span>
            ${[...st.sel].map((u) => `<span class="chip big">${av((by[u] || {}).display || u, 'xs')} ${esc((by[u] || {}).display || u)} <button class="linkbtn" style="color:var(--red-t)" data-act="tog" data-u="${u}" aria-label="Bỏ ${esc((by[u] || {}).display || u)} khỏi nhóm">✕</button></span>`).join('')}</div>
          <input class="input" placeholder="Tìm bạn để thêm vào nhóm" aria-label="Tìm bạn để thêm vào nhóm" value="${esc(st.q)}" data-in="q" id="nq">
          <div>${shown.map((f, i) => `<button class="row" style="width:100%;background:none;border:none;padding:8px 0;text-align:left;${i ? 'border-top:2px dashed var(--line2)' : ''}" data-act="tog" data-u="${f.username}" aria-pressed="${st.sel.has(f.username)}">
            ${av(f.display, 'sm')}<span class="grow col"><b style="font-size:14px">${esc(f.display)}</b><span class="small muted">${esc(f.phone || '@' + f.username)}</span></span>
            <span class="check ${st.sel.has(f.username) ? 'on' : ''}">${st.sel.has(f.username) ? ico('check', 16, 3.2) : ''}</span></button>`).join('') || '<div class="empty">Chưa có bạn nào. Kết bạn ở tab Nhóm trước nha.</div>'}</div>
        </div>
        <div class="card flat row">
          ${mascot('gucroi', 'width:44px', { fx: false })}
          <span class="grow col"><b>Tự nhắc người chưa trả</b><span class="small muted">Sau 24 giờ, AI nhắc khéo giùm bạn</span></span>
          <button class="switch ${st.remind ? 'on' : ''}" data-act="remind" aria-label="Tự nhắc người chưa trả" aria-pressed="${st.remind}"></button>
        </div>
      </div>
      <div class="actbar"><button class="btn yellow full" data-act="create" ${st.sel.size ? '' : 'disabled'}>${st.sel.size ? `Tạo nhóm · ${st.sel.size + 1} người` : 'Chọn ít nhất một bạn'}</button></div>
    </div>`;
  },
  after: () => { const el = App.st.focus && $(App.st.focus); if (el) { el.focus(); el.setSelectionRange(el.value.length, el.value.length); } },
  act: {
    icon: (el) => { App.st.icon = el.dataset.k; App.st.focus = null; draw(); },
    tog: (el) => { const s = App.st.sel; if (s.has(el.dataset.u)) s.delete(el.dataset.u); else s.add(el.dataset.u); App.st.focus = null; draw(); },
    q: (el) => { App.st.q = el.value; App.st.focus = '#nq'; draw(); },
    nm: (el) => { App.st.name = el.value; },
    remind: () => { App.st.remind = !App.st.remind; App.st.focus = null; draw(); },
    create: async () => {
      const name = (App.st.name || $('#gname').value).trim();
      if (!name) return toast('Đặt tên nhóm giúp mình nha', true);
      const g = await post('/api/groups', { name, members: [...App.st.sel], icon: App.st.icon, auto_remind: App.st.remind });
      toast('Đã tạo nhóm ' + g.name); go(`#/nhom/${g.id}`);
      setTimeout(() => celebrate(false), 450);
    },
  },
};

// ---------- 8b. chi tiết nhóm ----------
S.group = {
  load: async (p) => {
    const [groups, bills] = await Promise.all([api('/api/groups'), api(`/api/groups/${p.id}/bills`)]);
    const g = groups.find((x) => x.id === p.id);
    if (!g) throw new Error('Không tìm thấy nhóm');
    return { g, bills };
  },
  view: ({ g, bills }, st) => {
    const month = new Date().toISOString().slice(0, 7);
    const latest = bills[0] ? bills[0].created.slice(0, 7) : month;
    const inMonth = bills.filter((b) => b.created.startsWith(latest));
    const spent = inMonth.reduce((s, b) => s + (b.total || 0), 0);
    const recv = bills.filter((b) => b.is_owner).reduce((s, b) => s + (b.remaining || 0), 0);
    const list = st.all ? bills : bills.slice(0, 4);
    return `<div class="screen with-nav">
      <div class="hero" style="height:auto;padding-bottom:20px">
        <div class="row"><a href="#/nhom" class="iconbtn" aria-label="Quay lại bạn bè và nhóm">${ico('back', 20)}</a><span class="grow"></span>
          <button class="iconbtn" data-act="settings" aria-label="Cài đặt nhóm">${ico('gear', 20, 2.3)}</button></div>
        <div class="row" style="margin-top:10px;gap:14px">
          <span class="tile" style="width:76px;height:76px;border-radius:22px;border-width:3px;background:#fff;box-shadow:0 4px 0 var(--ink)">${mascot(g.icon || 'lennao', 'width:100%;height:100%', { fx: false })}</span>
          <span class="grow col"><b class="d" style="font-size:28px">${esc(g.name)}</b>
            <span class="row" style="gap:8px;margin-top:4px"><span class="avs">${g.members.slice(0, 6).map((m) => av(m.display, 'sm')).join('')}</span><span class="small" style="font-weight:700;color:var(--on-y);margin-left:8px">${g.members.length} thành viên</span></span></span>
        </div>
      </div>
      <div class="pad stack" style="margin-top:16px">
        <div class="row" style="gap:8px;align-items:stretch">
          <div class="card flat col grow center" style="padding:8px"><span class="small muted">Tháng ${+latest.slice(5)}</span><span class="money" style="font-size:22px"><span data-count="${inMonth.length}" data-fmt="int">${inMonth.length}</span> kèo</span></div>
          <div class="card flat col grow center" style="padding:8px"><span class="small muted">Tổng chi</span><span class="money" style="font-size:clamp(14px,4.2vw,18px);white-space:nowrap" data-count="${spent}">${money(spent)}</span></div>
          <div class="card flat col grow center" style="padding:8px"><span class="small muted">Đang chờ thu</span><span class="money" style="font-size:clamp(14px,4.2vw,18px);white-space:nowrap;color:var(--red-t)" data-count="${recv}">${money(recv)}</span></div>
        </div>
        <div class="row" style="gap:10px"><a class="btn yellow grow sm shine" href="#/keo/moi/chup?nhom=${g.id}" data-act="newHere">${ico('camera', 18, 2.3)}Chia kèo mới</a><button class="btn grow sm" data-act="remindAll">${ico('bell', 18, 2.3)}Nhắc cả nhóm</button></div>
        ${bubble('Đi lại quán cũ? Bấm <b>Làm lại kèo này</b> để dùng lại người và cách chia, khỏi chụp bill luôn!')}
        <div class="sec-title"><h2>Các kèo của nhóm</h2>${bills.length > 4 && !st.all ? `<button class="linkbtn" data-act="more">Xem ${bills.length - 4} kèo cũ hơn</button>` : ''}</div>
        ${list.length ? list.map((b) => `<div class="card" style="padding:10px 12px;cursor:pointer" data-act="openBill" data-id="${b.id}" data-owner="${b.is_owner ? 1 : ''}" data-tok="${b.mine ? b.mine.token : ''}" data-st="${b.status}">
          <div class="row">
            <span class="tile" style="width:40px;height:40px;background:var(--yellow-l);font-size:14px">${esc(b.title.split(/\s+/).map((w) => w[0]).join('').slice(0, 2).toUpperCase())}</span>
            <span class="grow col"><b class="d" style="font-size:17px">${esc(b.title)}</b><span class="small muted">${dm(b.created)} · ${b.people_count} người · ${b.total != null ? money(b.total) : 'nháp'}</span></span>
            ${b.me_state ? meChip(b.me_state) : stateChip(b.state)}
          </div>
          ${b.status === 'requested' ? `<div class="row" style="margin-top:8px"><div class="bar grow ${b.progress >= 100 ? 'ok' : ''}"><i style="width:${b.progress}%"></i></div><span class="small" style="font-weight:700">Đã trả ${b.paid_count}/${b.total_count}${b.remaining ? ` · còn ${money(b.remaining)}` : ''}</span></div>` : ''}
          ${b.status === 'requested' ? `<button class="btn xs yellow" style="margin-top:8px" data-act="repeat" data-id="${b.id}">${ico('redo', 14, 3)} Làm lại kèo này</button>` : ''}
        </div>`).join('') : '<div class="card flat empty">Nhóm chưa có kèo nào</div>'}
      </div>
      ${nav('group')}
    </div>`;
  },
  act: {
    more: () => { App.st.all = true; draw(); },
    newHere: () => { App.draft = null; go(`#/keo/moi/chup?nhom=${App.data.g.id}`); },
    openBill: async (el) => {
      if (el.dataset.owner) return go(`#/keo/${el.dataset.id}/${ownerStep(el.dataset.st)}`);
      if (el.dataset.tok) location.href = `/pay/${el.dataset.tok}?xem=keo`; // người được chia: xem cả kèo, dòng của mình có nút Trả ngay
    },
    repeat: async (el) => {
      busy(true, 'Đang làm lại kèo...', 'Dùng lại người, món và cách chia cũ', 'tang2');
      try { const b = await post(`/api/bills/${el.dataset.id}/repeat`); go(`#/keo/${b.id}/chot`); } finally { busy(false); }
    },
    remindAll: async () => {
      await loadMe();
      let n = 0;
      for (const b of App.data.bills.filter((x) => x.is_owner && x.remaining > 0)) {
        const r = await post(`/api/bills/${b.id}/remind`, { tone: App.settings.tone || 'khéo' });
        n += r.results.filter((x) => x.sent).length;
      }
      toast(n ? `Đã nhắc ${n} người trong nhóm` : 'Không có ai cần nhắc lúc này');
    },
    settings: () => {
      const g = App.data.g;
      sheet(`<h2>Cài đặt nhóm</h2>
        <label class="field">Tên nhóm<input class="input" id="sgn" value="${esc(g.name)}"></label>
        <div class="row"><span class="grow col"><b>Tự nhắc người chưa trả</b><span class="small muted">Sau 24 giờ kể từ lúc gửi link</span></span>
          <button class="switch ${g.auto_remind ? 'on' : ''}" data-act="ar" aria-pressed="${g.auto_remind}" aria-label="Tự nhắc người chưa trả"></button></div>
        <button class="btn yellow" data-act="save">Lưu</button>
        <button class="btn" style="color:var(--red-t)" data-act="leave">Rời nhóm</button>`, {
        ar: (el) => { el.classList.toggle('on'); },
        save: async () => {
          App.data.g = await api(`/api/groups/${g.id}`, { method: 'PATCH', json: { name: $('#sgn').value, auto_remind: $('#sheet .switch').classList.contains('on') } });
          closeSheet(); draw(); toast('Đã lưu');
        },
        leave: async () => {
          closeSheet();
          if (await confirmSheet('Rời nhóm?', `Bạn sẽ không thấy các kèo mới của ${g.name} nữa.`, 'Rời nhóm', true)) { await post(`/api/groups/${g.id}/leave`); go('#/nhom'); }
        },
      });
    },
  },
};

// ---------- 9. tab Tôi ----------
const TOGGLES = [
  ['fee_by_share', 'Chia phí phục vụ và VAT theo phần ăn', 'Ai ăn nhiều chịu phí nhiều hơn'],
  ['round', 'Làm tròn đến 100đ', 'Phần lẻ người trả quán chịu'],
  ['auto_remind', 'Tự nhắc người chưa trả', 'Sau 24 giờ kể từ lúc gửi link'],
  ['recap', 'Tham gia tổng kết tháng', 'Hiện danh hiệu của bạn trong story nhóm'],
];
S.me = {
  load: async () => {
    const [p, payees] = await Promise.all([loadMe(true), api('/api/payees')]);
    return { p, payees };
  },
  view: ({ p, payees }) => {
    const s = p.stats, rep = s.reputation;
    return `<div class="screen with-nav">
      <div style="background:var(--blue);color:#fff;border-bottom:3px solid var(--ink);border-radius:0 0 32px 32px;padding:18px 20px 64px;position:relative">
        <div class="row" style="justify-content:space-between"><h1 class="d" style="margin:0;font-size:30px">Tôi</h1>
          <button class="btn xs" data-act="myQr">${ico('qr', 16, 2.3)} Mã của tôi</button></div>
        <div class="row" style="margin-top:12px;gap:14px">
          <span style="position:relative">${av(p.display, 'lg')}<button class="iconbtn sm" style="position:absolute;right:-6px;bottom:-4px;width:28px;height:28px;border-radius:14px" data-act="edit" aria-label="Sửa hồ sơ">${ico('pen', 14, 2.5)}</button></span>
          <span class="grow col"><b class="d" style="font-size:24px">${esc(p.display)}</b><span class="small" style="color:#E3ECFF">${esc(p.phone_masked || 'Chưa có số điện thoại')} · @${esc(p.username)}</span>
            <span class="chip big Y" style="align-self:flex-start;margin-top:6px;color:var(--ink)">${esc(p.title)}</span></span>
        </div>
      </div>
      <div class="pad stack" style="margin-top:-44px;position:relative">
        <div class="row" style="gap:8px;align-items:stretch">
          <div class="card col grow center" style="padding:8px"><span class="money" style="font-size:24px" data-count="${s.bills_joined}" data-fmt="int">${s.bills_joined}</span><span class="small muted">Đã chia kèo</span></div>
          <div class="card col grow center" style="padding:8px"><span class="money" style="font-size:24px" data-count="${s.advanced}" data-fmt="int">${s.advanced}</span><span class="small muted">Ứng trước</span></div>
          <div class="card col grow center" style="padding:8px"><span class="money" style="font-size:24px">${s.on_time_pct != null ? `<span data-count="${s.on_time_pct}" data-fmt="int">${s.on_time_pct}</span>%` : '—'}</span><span class="small muted">Trả đúng hạn</span></div>
        </div>
        <div class="card yellow row" style="position:relative;box-shadow:none;border-width:2.5px">
          <span class="grow col"><b class="d" style="font-size:20px">Uy tín trả tiền: ${esc(rep.label)}</b>
            <span class="small" style="color:var(--on-y);font-weight:600">${s.avg_pay_hours != null ? `${s.faster_than_pct != null ? `Bạn trả nhanh hơn ${s.faster_than_pct}% bạn bè, ` : ''}trung bình ${s.avg_pay_hours < 1 ? Math.max(1, Math.round(s.avg_pay_hours * 60)) + ' phút' : Math.round(s.avg_pay_hours) + ' giờ'} sau khi nhận link.` : 'Trả vài kèo là có điểm uy tín nha.'}</span></span>
          ${mascot('100', 'width:74px;margin:-20px -6px -12px 0;transform:rotate(8deg)')}
        </div>
        <div class="sec-title"><h2>Tài khoản nhận tiền</h2><span class="small muted">Bạn bè chuyển vào đây</span></div>
        <div class="card flat" style="padding:4px 14px">
          ${payees.map((x, i) => `<div class="row" style="padding:10px 0;${i ? 'border-top:2px dashed var(--line2)' : ''}">
            <span class="tile" style="width:40px;height:40px;background:${x.bank_name.includes('MoMo') ? 'var(--pink)' : 'var(--lblue)'}">${ico('wallet', 20, 2.3)}</span>
            <span class="grow col"><b style="font-size:14px">${esc(x.bank_name)} · ${esc(x.account_masked)}</b><span class="small muted nowrap">${esc(x.account_name || x.label)}</span></span>
            ${x.is_default ? '<span class="chip big Y">Mặc định</span>' : `<button class="btn xs" data-act="def" data-id="${x.id}">Đặt mặc định</button>`}</div>`).join('') || '<div class="empty">Chưa có tài khoản nào</div>'}
          <button class="btn sm full" style="border-style:dashed;box-shadow:none;margin:6px 0 10px" data-act="addPayee">${ico('qr', 18, 2.3)}Thêm tài khoản bằng mã QR</button>
        </div>
        <div class="sec-title"><h2>Cài đặt chia bill</h2></div>
        <div class="card flat" style="padding:4px 14px">
          ${TOGGLES.map(([k, t, sub], i) => `<div class="row" style="padding:10px 0;${i ? 'border-top:2px dashed var(--line2)' : ''}"><span class="grow col"><b style="font-size:14px">${t}</b><span class="small muted">${sub}</span></span>
            <button class="switch ${p.settings[k] ? 'on' : ''}" data-act="flip" data-k="${k}" aria-label="${esc(t)}" aria-pressed="${!!p.settings[k]}"></button></div>`).join('')}
          <div style="padding:10px 0;border-top:2px dashed var(--line2)"><b style="font-size:14px">Kiểu nhắc nợ mặc định</b><div class="small muted" style="margin-bottom:8px">AI viết lời nhắc theo kiểu này</div>
            <div class="seg"><button class="${p.settings.tone === 'khéo' ? 'on' : ''}" data-act="tone" data-v="khéo">Khéo</button><button class="${p.settings.tone === 'lầy' ? 'on' : ''}" data-act="tone" data-v="lầy">Lầy</button></div></div>
        </div>
        <div class="sec-title"><h2>Khác</h2></div>
        <div class="card flat" style="padding:4px 14px">
          ${[['mic', 'Giọng nói AI', 'Tiếng Việt', 'voiceHelp'], ['bell', 'Thông báo', 'Trong app', 'notes'], ['ledger', 'Bảo mật', 'Mật khẩu', 'password'], ['user', 'Trợ giúp', 'Cách dùng', 'help']].map(([ic, t, v, act], i) => `<button class="row" style="width:100%;background:none;border:none;padding:11px 0;text-align:left;${i ? 'border-top:2px dashed var(--line2)' : ''}" data-act="${act}">${ico(ic, 20, 2.3)}<b class="grow" style="font-size:14px">${t}</b><span class="small muted">${v}</span>${ico('right', 16, 3)}</button>`).join('')}
        </div>
        <button class="btn full" style="color:var(--red-t)" data-act="logout">${ico('logout', 20, 2.5)}Đăng xuất</button>
      </div>
      ${nav('me')}
    </div>`;
  },
  act: {
    myQr: () => myQrSheet(),
    def: async (el) => { await post(`/api/payees/${el.dataset.id}/default`); App.data.payees = await api('/api/payees'); draw(); toast('Đã đặt làm tài khoản mặc định'); },
    addPayee: () => payeeSheet([], async () => { App.data.payees = await api('/api/payees'); draw(); }),
    flip: async (el) => {
      const k = el.dataset.k;
      App.data.p.settings = await put('/api/me/settings', { [k]: !App.data.p.settings[k] });
      App.settings = App.data.p.settings; draw();
    },
    tone: async (el) => { App.data.p.settings = await put('/api/me/settings', { tone: el.dataset.v }); App.settings = App.data.p.settings; draw(); },
    edit: () => sheet(`<h2>Sửa hồ sơ</h2>
      <label class="field">Tên hiển thị<input class="input" id="pd" value="${esc(App.data.p.display)}"></label>
      <label class="field">Số điện thoại<input class="input" id="pp" type="tel" inputmode="tel" value="${esc(App.data.p.phone || '')}" placeholder="0909 123 168"></label>
      <button class="btn yellow" data-act="save">Lưu</button>`, {
      save: async () => {
        const p = await put('/api/me/profile', { display: $('#pd').value, phone: $('#pp').value });
        App.data.p = p; App.me.display = p.display; closeSheet(); draw(); toast('Đã lưu hồ sơ');
      },
    }),
    notes: () => homeAct.notes(),
    voiceHelp: () => sheet(`<h2>Nói cách chia thế nào?</h2>
      ${bubble('Cứ nói tự nhiên như kể cho bạn nghe. Mình hiểu tên người, tên món, "bao", "không ăn", "chia đôi", "gấp đôi".')}
      <div class="card flat stack" style="gap:8px;font-size:14px;line-height:1.45">
        <span>• "Lẩu với bò chia đều. Nam không ăn tôm."</span>
        <span>• "Pizza của Lan với Minh. Huy bao nước."</span>
        <span>• "Bia thì Khoa uống gấp đôi Phúc."</span>
        <span>• "Chia đều hết" (cả kèo chia đều)</span>
      </div>
      <div class="small muted">Chỗ nào chưa chắc, AI sẽ hỏi lại thay vì đoán. Số tiền do máy tính tính, không do AI đoán.</div>
      <button class="btn yellow" data-act="close">Hiểu rồi</button>`),
    password: () => sheet(`<h2>Đổi mật khẩu</h2>
      <label class="field">Mật khẩu hiện tại<input class="input" id="pw0" type="password" autocomplete="current-password"></label>
      <label class="field">Mật khẩu mới (tối thiểu 6 ký tự)<input class="input" id="pw1" type="password" autocomplete="new-password"></label>
      <button class="btn yellow" data-act="save">Đổi mật khẩu</button>`, {
      save: async () => { await post('/api/auth/password', { old: $('#pw0').value, new: $('#pw1').value }); closeSheet(); toast('Đã đổi mật khẩu'); },
    }),
    help: () => sheet(`<h2>Dùng AI bao? trong 4 bước</h2>
      <div class="card flat stack" style="gap:10px;font-size:14px;line-height:1.45">
        <span><b>1. Chụp bill.</b> Bấm nút máy ảnh vàng. Bill dài chụp nhiều ảnh, nhiều bill thì bấm "Thêm bill mới".</span>
        <span><b>2. Kiểm tra món.</b> Món nào AI đọc chưa chắc sẽ tô vàng, bấm bút chì để sửa.</span>
        <span><b>3. Chọn người và nói cách chia.</b> Giữ nút đỏ rồi nói, hoặc bấm "Gõ chữ".</span>
        <span><b>4. Chốt sổ và gửi link.</b> Mỗi người nhận link riêng có mã QR đúng số tiền. Tiền về đúng mã là tự đánh dấu đã trả.</span>
      </div>
      ${bubble('Người chưa dùng app vẫn trả được: họ mở link bằng trình duyệt, không cần cài gì.')}
      <button class="btn yellow" data-act="newKeo">Bắt đầu chia kèo</button>`),
    logout: async () => { await post('/api/auth/logout'); App.me = null; App.settings = null; go('#/dang-nhap'); },
  },
};

// ---------- kết bạn qua link ----------
S.addFriend = {
  load: async (p) => {
    if (p.u === App.me.username) { setTimeout(() => go('#/nhom')); return null; }
    const r = await post('/api/friends/request', { username: p.u });
    setTimeout(() => { toast(r.status === 'accepted' ? 'Hai bạn đã là bạn bè!' : 'Đã gửi lời mời kết bạn'); go('#/nhom'); }, 50);
    return null;
  },
  view: () => '<div class="screen"></div>',
};
