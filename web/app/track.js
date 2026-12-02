/* Theo dõi thanh toán và Tổng kết tháng. */
'use strict';

// ---------- 5. theo dõi thanh toán ----------
/** Khối xanh đậm đầu trang theo dõi: đã thu, còn lại, thanh tiến độ từng người, bục "Ai trả nhanh nhất?".
 *  Dùng chung cho người tạo kèo (S.track) và trang "cả kèo" của người được chia (pay.js).
 *  o.left / o.right: nút hai bên tiêu đề; o.sub: dòng phụ; o.from: số cũ để chạy số; o.celebrate: 'big' | 'small'. */
function trackBand(t, o = {}) {
  const from = o.from || {};
  const segColor = (s, i) => (s.paid ? ['#9CC8FF', '#A8E6C9', '#FFD9A8', '#FFB3C7', '#FFE7A1'][i % 5] : '#fff');
  const r1 = t.ranking[0], r2 = t.ranking[1], r3 = t.ranking[2];
  const ago = (s) => (s < 3600 ? `sau ${Math.max(1, Math.round(s / 60))} phút` : s < 86400 ? `sau ${Math.round(s / 3600)} giờ` : `sau ${Math.round(s / 86400)} ngày`);
  const empty = [1, 2, 3].filter((k) => !t.ranking[k - 1]); // các bậc chưa có ai, gợi ý người còn nợ theo cặp
  const hint = (place) => { const i = empty.indexOf(place); return t.owing.slice(i * 2, i * 2 + 2).map((x) => shortName(x.member)).join(' hay '); };
  const podium = (x, place, h, bg) => `<div class="p">
    ${x ? `${av(x.member)}<b style="font-size:13px;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(x.member)}</b><span class="pill">${money(x.amount)}</span><span class="small nowrap" style="color:#D5DDF0">${ago(x.seconds_after_sent)}</span>`
      : `<span class="av" style="background:#fff">?</span><b style="font-size:13px">Ai đây?</b><span class="small nowrap" style="color:#D5DDF0;max-width:100%;overflow:hidden;text-overflow:ellipsis">${esc(hint(place) || '...')}</span>`}
    <div class="blk" style="height:${h}px;background:${bg}">${place}</div></div>`;
  return `<div class="band">
    <div class="row">${o.left || ''}
      <span class="grow col" style="min-width:0"><b class="d" style="font-size:24px;overflow-wrap:anywhere">Kèo ${esc(String(t.title).replace(/^Kèo\s+/i, ''))}</b><span class="small" style="color:#D5DDF0">${o.sub || `${dm(t.created)} · Tổng ${money(t.total)}`}</span></span>
      ${o.right || ''}</div>
    <div class="row" style="justify-content:space-between;margin-top:14px;align-items:flex-end">
      <span class="col"><span class="small" style="color:#D5DDF0">Đã thu</span><span class="money" style="font-size:28px;color:var(--yellow)" data-count="${t.collected}" ${from.collected != null ? `data-from="${from.collected}" data-delay="0"` : ''}>${money(t.collected)}</span></span>
      <span class="col" style="align-items:flex-end"><span class="small" style="color:#D5DDF0">Còn</span><span class="money" style="font-size:22px;text-align:right" data-count="${t.remaining}" ${from.remaining != null ? `data-from="${from.remaining}" data-delay="0"` : ''}>${money(t.remaining)}</span></span>
    </div>
    <div class="seg-bar" style="margin-top:8px">${t.segments.map((s, i) => `<span style="flex:0 0 ${s.pct}%;background:${segColor(s, i)};${s.paid ? '' : 'background-image:repeating-linear-gradient(135deg,#fff 0 6px,#F3EDE0 6px 12px)'}" title="${esc(s.member)}">${esc(initial(s.member))}</span>`).join('')}</div>
    ${o.celebrate === 'big' ? '<i hidden data-celebrate="big" data-celebrate-delay="300"></i>' : o.celebrate === 'small' ? '<i hidden data-celebrate="small" data-celebrate-delay="700"></i>' : ''}
    ${t.settled ? `<div class="row" style="margin-top:16px;justify-content:center">${mascot('100', 'width:90px', { cls: 'stamp' })}<b class="d" style="font-size:26px;color:var(--yellow)">Thu đủ rồi!</b></div>` : `
    <h2 class="d center" style="margin:16px 0 8px;font-size:20px">Ai trả nhanh nhất?</h2>
    <div class="podium">${podium(r2, 2, 70, 'var(--lblue)')}${podium(r1, 1, 98, 'var(--yellow)')}${podium(r3, 3, 52, '#fff')}</div>`}
  </div>`;
}
S.track = {
  load: async (p) => {
    const [t, bill] = await Promise.all([api(`/api/bills/${p.id}/tracking`), api(`/api/bills/${p.id}`)]);
    return { t, bill };
  },
  enter: (p) => {
    every(5000, async () => {
      if (document.hidden || App.name !== 'track') return;
      let t;
      try { t = await api(`/api/bills/${p.id}/tracking`); } catch (e) { return; }
      paidFx(App.data.t, t);
      App.data.t = t; draw();
    });
    if (p.q.get('moi')) setTimeout(() => { if (App.name === 'track') S.track.act.shareAll(); }, 1300);
  },
  after: () => { App.st.from = null; },
  view: ({ t, bill }, st, p) => {
    const owing = t.owing.map((o) => {
      const late = (o.state.code === 'not_opened' || o.state.code === 'opened') && o.state.days >= 1; // quá 1 ngày chưa trả
      const color = { agreed: '#8A5A00', claimed_paid: '#0F7A43' }[o.state.code] || (late ? '#7A1610' : 'var(--muted)');
      const head = `${av(o.member)}<span class="grow col"><b style="font-size:15px">${esc(o.member)} · ${money(o.missing)}</b><span style="font-size:12px;font-weight:700;color:${color}">${esc(o.state.label)}</span></span>`;
      if (!late) {
        return `<button class="card flat row" style="width:100%;text-align:left;padding:10px 12px;border-radius:18px" data-act="person" data-m="${esc(o.member)}" aria-label="Thao tác với ${esc(o.member)}">${head}
          <span class="tile" style="width:38px;height:38px;border-radius:19px;border-width:2px;background:${o.state.code === 'claimed_paid' ? 'var(--mint)' : 'var(--yellow-l)'}">${ico(o.state.code === 'claimed_paid' ? 'check' : 'clock', 18, 2.3)}</span></button>`;
      }
      return `<div class="card pink stack" style="box-shadow:none;border-width:2.5px;padding:12px;gap:10px">
        <div class="row">${head}${mascot('gucroi', 'width:76px;margin:-10px -2px -8px 0;transform:rotate(-4deg)')}</div>
        ${o.can_remind ? bubble(`Chọn kiểu nhắc nè. Kiểu khéo: "${esc(o.member)} ơi, phần ${esc(t.title)} của bạn ${money(o.missing)} nha!"`)
          : bubble(`Vừa nhắc ${esc(o.member)} rồi. Đợi một chút rồi nhắc tiếp nha.`)}
        <div class="row" style="gap:10px">
          <button class="btn sm grow" style="height:46px;font-size:16px" data-act="remind" data-m="${esc(o.member)}" data-tone="khéo" ${o.can_remind ? '' : 'disabled'}>Nhắc khéo</button>
          <button class="btn sm blue grow" style="height:46px;font-size:16px" data-act="remind" data-m="${esc(o.member)}" data-tone="lầy" ${o.can_remind ? '' : 'disabled'}>Nhắc lầy</button>
          <button class="iconbtn sh" style="width:46px;height:46px;border-radius:14px" data-act="person" data-m="${esc(o.member)}" aria-label="Thêm thao tác với ${esc(o.member)}">${ico('more', 20, 3)}</button>
        </div></div>`;
    }).join('');
    return `<div class="screen with-nav">
      ${trackBand(t, {
        from: st.from,
        left: `<button class="iconbtn" data-act="goBack" data-fallback="#/" aria-label="Quay lại">${ico('back', 20)}</button>`,
        right: `<button class="iconbtn" data-act="shareAll" aria-label="Chia sẻ link cho mọi người">${ico('share', 18, 2.5)}</button>`,
        celebrate: p.q.get('moi') ? 'big' : t.settled ? 'small' : '',
      })}
      <div class="pad stack" style="margin-top:18px">
        ${t.owing.length ? `<div class="sec-title"><h2>Còn đang nợ</h2><span class="small muted">${t.owing.length} người</span></div>${owing}` : `<div class="card mint center" style="box-shadow:none"><b class="d" style="font-size:20px">Mọi người trả hết rồi</b><div class="small">Kèo này xong. Hẹn kèo sau!</div></div>`}
      </div>
      ${nav('home')}
    </div>`;
  },
  act: {
    remind: async (el) => {
      const r = await post(`/api/bills/${App.params.id}/remind`, { member: el.dataset.m, tone: el.dataset.tone });
      const x = r.results[0];
      if (x && x.sent) sheet(`<h2>Đã nhắc ${esc(el.dataset.m)}</h2>${bubble(esc(x.text))}<button class="btn yellow" data-act="close">Ok</button>`);
      else toast('Vừa nhắc rồi, để lát nữa nhé');
      App.data.t = await api(`/api/bills/${App.params.id}/tracking`); draw();
    },
    person: (el) => {
      const o = App.data.t.owing.find((x) => x.member === el.dataset.m);
      const r = App.data.bill.requests.find((x) => x.member === el.dataset.m);
      if (!o || !r) return;
      sheet(`<div class="row">${av(o.member, 'lg')}<span class="grow col"><b class="d" style="font-size:24px">${esc(o.member)}</b>
          <span class="money" style="font-size:20px;color:var(--blue)">${money(o.missing)}</span>${stateChip(o.state)}</span></div>
        ${o.state.code === 'claimed_paid' ? bubble(`${esc(o.member)} báo đã chuyển. Kiểm tra tài khoản, thấy tiền về thì bấm <b>Đã nhận tiền</b> nha.`) : ''}
        ${o.reminders ? `<div class="small muted">Đã nhắc ${o.reminders} lần</div>` : ''}
        <div class="row" style="gap:10px">
          <button class="btn sm grow" data-act="remind" data-m="${esc(o.member)}" data-tone="khéo" ${o.can_remind ? '' : 'disabled'}>Nhắc khéo</button>
          <button class="btn sm blue grow" data-act="remind" data-m="${esc(o.member)}" data-tone="lầy" ${o.can_remind ? '' : 'disabled'}>Nhắc lầy</button>
        </div>
        ${o.can_remind ? '' : '<div class="small muted center">Vừa nhắc rồi, mỗi người nhắc tối đa một lần mỗi 12 giờ</div>'}
        <button class="btn sm" data-act="link" data-tok="${r.token}" data-m="${esc(o.member)}">${ico('share', 18, 2.5)}Gửi lại link trả tiền</button>
        <button class="btn sm yellow" data-act="got" data-m="${esc(o.member)}">${ico('check', 18, 3)}Đã nhận tiền (tiền mặt hoặc đã thấy về)</button>`, {
        remind: (b) => { closeSheet(); return S.track.act.remind(b); },
        link: (b) => S.track.act.link(b),
        got: (b) => { closeSheet(); return S.track.act.got(b); },
      });
    },
    got: async (el) => {
      if (!(await confirmSheet(`Đã nhận tiền của ${el.dataset.m}?`, 'Bấm khi bạn thấy tiền về tài khoản hoặc nhận tiền mặt.', 'Đã nhận'))) return;
      await post(`/api/bills/${App.params.id}/received`, { member: el.dataset.m });
      const t = await api(`/api/bills/${App.params.id}/tracking`);
      paidFx(App.data.t, t, false);
      App.data.t = t; draw(); toast(`Đã ghi nhận ${el.dataset.m} trả`);
    },
    link: async (el) => shareOrCopy(`${location.origin}/pay/${el.dataset.tok}`, `${el.dataset.m} ơi, phần của bạn trong kèo ${App.data.t.title} đây nè:`),
    shareAll: () => {
      const reqs = App.data.bill.requests;
      sheet(`<h2>Gửi link cho từng người</h2>
        ${bubble('Bạn bè có app sẽ nhận thông báo ngay. Người chưa dùng app thì bấm <b>Gửi</b> để chia sẻ link qua Zalo, Messenger.')}
        ${reqs.map((r) => `<div class="card flat row" style="padding:8px 12px">${av(r.member, 'sm')}
          <span class="grow col"><b style="font-size:14px">${esc(r.member)}</b><span class="small muted">${r.username ? 'Đã báo trong app' : 'Chưa dùng app'} · ${money(r.amount)}</span></span>
          <button class="btn xs yellow" data-act="send1" data-tok="${r.token}" data-m="${esc(r.member)}">Gửi</button></div>`).join('')}
        <button class="btn" data-act="close">Xong</button>`, {
        send1: (el) => shareOrCopy(`${location.origin}/pay/${el.dataset.tok}`, `${el.dataset.m} ơi, phần của bạn trong kèo ${App.data.t.title} đây nè:`),
      });
    },
  },
};

/** Có tiền mới về: số chạy từ cũ lên mới, pháo giấy, báo tên người vừa trả. Thu đủ thì ăn mừng to. */
function paidFx(old, t, announce = true) {
  if (!old || t.collected <= old.collected) return;
  App.st.from = { collected: old.collected, remaining: old.remaining };
  const who = t.ranking.filter((r) => !old.ranking.some((o) => o.member === r.member)).map((r) => r.member);
  if (announce) toast(who.length ? `${who.join(', ')} vừa trả tiền!` : 'Có tiền mới về!');
  if (t.settled) setTimeout(() => celebrate(true), 200);
  else { haptic([10, 40, 10]); confetti({ x: 0.5, y: 0.22, n: 55, spread: 130, power: 0.8 }); }
}

// ---------- 7. tổng kết tháng (story 9:16) ----------
const AWARD_STK = { phu_ba: 'lennao', tra_muon: 'gucroi', mon_ruot: 'tang2' };
S.recap = {
  load: async (p) => {
    const q = new URLSearchParams();
    if (p.q.get('nhom')) q.set('group_id', p.q.get('nhom'));
    if (p.q.get('thang')) q.set('month', p.q.get('thang'));
    return api('/api/recap' + (q.toString() ? '?' + q : ''));
  },
  view: (r) => {
    const m = r.month ? `${r.month.slice(5)}/${r.month.slice(0, 4)}` : '';
    return `<div class="screen with-nav" style="padding:16px 18px calc(var(--navh) + 70px)">
      <div class="story" id="story">
        <svg viewBox="0 0 390 693" preserveAspectRatio="none" aria-hidden="true" style="position:absolute;inset:0;width:100%;height:100%">
          <path d="M240 60l3 7 7 3-7 3-3 7-3-7-7-3 7-3z" fill="#fff" stroke="#13203F" stroke-width="2"/>
          <circle cx="360" cy="610" r="4" fill="#13203F"/>
          <circle cx="22" cy="560" r="4" fill="#fff" stroke="#13203F" stroke-width="2"/>
        </svg>
        <div class="row" style="position:relative;justify-content:space-between">
          <span class="brand"><img src="${A}img/logo.png" alt="" style="width:32px;height:32px;border-radius:10px"><span style="font-size:14px;letter-spacing:.06em">AI BAO? · THÁNG ${esc(m)}</span></span>
          <a href="#/" class="iconbtn sm" aria-label="Đóng" data-html2canvas-ignore>${ico('x', 16, 3)}</a>
        </div>
        ${r.bills ? `
        <div style="position:relative;height:176px">
          <span style="font-size:15px;font-weight:700">${esc(r.group.name)} đã đi</span>
          <div class="d" style="font-size:clamp(50px,15.5vw,72px);line-height:.95"><span data-count="${r.bills}" data-fmt="int" data-delay="250" data-dur="700">${r.bills}</span> kèo</div>
          <div class="d rc-money" style="display:inline-block;margin-top:6px;background:var(--red);color:#fff;border:2.5px solid var(--ink);border-radius:14px;padding:2px 12px;font-size:clamp(21px,6.6vw,28px);transform:rotate(-2deg)"><span data-count="${r.total}" data-delay="550" data-dur="900">${money(r.total)}</span></div>
          <span style="display:block;margin-top:6px;font-size:13px;font-weight:600;max-width:min(180px,calc(100% - 128px))">≈ ${r.teas} ly trà đào. Không ai cản nổi.</span>
          ${mascot('chaytui', 'position:absolute;right:-8px;top:-6px;width:clamp(100px,31vw,128px);transform:rotate(8deg)')}
        </div>
        <div style="position:relative;align-self:flex-start;max-width:100%;background:var(--navy);color:#fff;border:3px solid var(--ink);border-radius:18px;box-shadow:0 4px 0 var(--ink);padding:8px 16px;transform:rotate(-1.5deg)">
          <span style="display:block;font-size:11px;font-weight:700;color:var(--yellow-l);letter-spacing:.05em">DANH HIỆU NHÓM</span>
          <span class="d" style="font-size:23px;line-height:1.1">${esc(r.title)}</span>
        </div>
        <div style="position:relative;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin-top:4px">${r.awards.map((a, i) => `<div class="award" style="transform:rotate(${[-3, 2, -2][i % 3]}deg)">
          ${mascot(AWARD_STK[a.key], 'width:100%;height:88px', { fx: false })}
          <b style="font-size:10.5px;color:var(--red-t);letter-spacing:.03em">${esc(a.title)}</b>
          <b class="d" style="font-size:18px">${esc(a.who)}</b><span style="font-size:10.5px;color:var(--sec);line-height:1.3">${esc(a.why)}</span></div>`).join('')}</div>
        <div class="row" style="position:relative;margin-top:auto;justify-content:center;gap:6px;font-size:12px;font-weight:800;opacity:.85">
          <img src="${A}img/logo.png" alt="" style="width:22px;height:22px;border-radius:7px;border:2px solid var(--ink)">Chia bill bằng AI bao? · AI nấy trả.</div>`
        : `<div class="empty" style="margin:auto 0;color:var(--ink)">${mascot('gucroi')}Tháng này chưa có kèo nào. Đi kèo đi rồi quay lại xem nha!</div>`}
      </div>
      ${r.bills ? '<i hidden data-celebrate="rain" data-celebrate-delay="450"></i>' : ''}
      ${r.months.length > 1 ? `<div class="row" style="flex-wrap:wrap;gap:6px;margin-top:14px">${r.months.slice(0, 6).map((mo) => `<a class="chip big ${mo === r.month ? 'Y' : ''}" style="text-decoration:none;color:var(--ink)" href="#/tong-ket?thang=${mo}">Tháng ${+mo.slice(5)}${mo.slice(0, 4) !== String(new Date().getFullYear()) ? '/' + mo.slice(0, 4) : ''}</a>`).join('')}</div>` : ''}
      ${r.groups.length > 1 ? `<div class="row" style="flex-wrap:wrap;gap:6px;margin-top:8px">${r.groups.map((g) => `<a class="chip big ${g.id === r.group.id ? 'b' : ''}" style="text-decoration:none;color:var(--ink)" href="#/tong-ket?thang=${r.month}&nhom=${g.id}">${esc(g.name)}</a>`).join('')}</div>` : ''}
      ${r.bills ? `<button class="btn blue full shine" style="margin-top:16px" data-act="brag">${ico('share', 20, 2.5)}Khoe lên TikTok / Instagram</button>` : ''}
      ${nav('recap')}
    </div>`;
  },
  act: {
    brag: async () => {
      busy(true, 'Đang làm ảnh story', '', 'do');
      const story = $('#story');
      story.classList.add('exporting'); // chụp đứng hình, không dính linh vật đang nhảy dở
      try {
        if (!window.html2canvas) await new Promise((res, rej) => { const s = document.createElement('script'); s.src = A + 'vendor/html2canvas.min.js'; s.onload = res; s.onerror = rej; document.head.appendChild(s); });
        const el = $('#story');
        const canvas = await window.html2canvas(el, { backgroundColor: null, scale: 1080 / el.offsetWidth, useCORS: true });
        const blob = await new Promise((r) => canvas.toBlob(r, 'image/png'));
        const file = new File([blob], 'ai-bao-tong-ket.png', { type: 'image/png' });
        busy(false);
        if (navigator.canShare && navigator.canShare({ files: [file] })) {
          await navigator.share({ files: [file], title: 'Tổng kết tháng · AI bao?' }).catch(() => {});
        } else {
          const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = file.name; a.click();
          toast('Đã tải ảnh story về máy');
        }
      } finally { busy(false); story.classList.remove('exporting'); }
    },
  },
};
