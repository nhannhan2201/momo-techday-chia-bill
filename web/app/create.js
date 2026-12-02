/* Luồng tạo kèo: chụp bill → kiểm tra ảnh → kiểm tra món → chọn người → nói cách chia → chốt số tiền. */
'use strict';

function ensureDraft() {
  if (!App.draft) App.draft = { bills: [{ name: 'Bill 1', photos: [] }], sel: 0, groupId: null };
  return App.draft;
}
const photoCount = (d) => d.bills.reduce((s, b) => s + b.photos.length, 0);
// kèo nhập tay chưa có món nào: thoát khỏi luồng thì xóa luôn, khỏi thành "Nháp" trống ở trang chủ
async function dropIfEmpty(id) {
  try {
    const b = await api(`/api/bills/${id}`);
    const empty = !(b.bills || []).some((x) => ((x.receipt || {}).items || []).length);
    if (empty && b.status !== 'requested') await api(`/api/bills/${id}`, { method: 'DELETE' });
  } catch (e) { /* kèo đã bị xóa hoặc mất mạng: bỏ qua */ }
}

// ---------- 2a. khung chụp bill ----------
let camStream = null;
S.camera = {
  skeleton: false,
  load: async (p) => {
    const d = ensureDraft();
    if (p.q.get('nhom')) d.groupId = p.q.get('nhom');
    if (p.q.get('bill') === 'new') { d.bills.push({ name: `Bill ${d.bills.length + 1}`, photos: [] }); d.sel = d.bills.length - 1; history.replaceState(null, '', '#/keo/moi/chup'); }
    else if (p.q.get('bill')) d.sel = Math.min(+p.q.get('bill'), d.bills.length - 1);
    d.retake = p.q.get('re') || null;
    return null;
  },
  view: () => {
    const d = App.draft, b = d.bills[d.sel];
    return `<div class="cam">
      <header class="top">
        <a href="#" data-act="exit" class="iconbtn" aria-label="Quay lại">${ico('back', 20)}</a>
        <h1>Chụp bill</h1><span class="step" style="margin-left:auto">Bước 1/3</span>
        <button class="iconbtn" data-act="flash" aria-label="Bật đèn flash" id="flashBtn">${ico('flash', 20, 2.3)}</button>
      </header>
      <div style="padding:0 22px">${bubble(d.retake ? 'Chụp lại ảnh này cho rõ hơn nha!' : `Đặt cả tờ bill vào khung nha! Đang chụp cho <b>${esc(b.name)}</b>.`)}</div>
      <div class="viewfinder" id="vf">
        <video id="vid" playsinline muted autoplay></video>
        <div class="ph" id="ph"><span class="spin" style="border-color:#fff;border-right-color:transparent"></span>Đang mở máy ảnh...</div>
        <i class="scanline" aria-hidden="true"></i>
        <span class="corner tl"></span><span class="corner tr"></span><span class="corner bl"></span><span class="corner br"></span>
      </div>
      <p class="center" style="margin:10px 0 0;font-size:13px;color:#D5DDF0">Bill dài thì chụp nhiều ảnh, mình tự ghép lại.</p>
      <div class="camsheet stack" style="gap:12px">
        <div class="seg"><button class="on" type="button">Chụp bill</button><button type="button" data-act="manual">Nhập tay</button></div>
        <div class="row" style="justify-content:space-between">
          <label class="btn sm" style="width:96px">${ico('image', 18, 2.3)}Thư viện<input type="file" accept="image/*" multiple class="sr" data-change="pickFiles"></label>
          <button class="shutter" data-act="shoot" aria-label="Chụp ảnh"><i></i></button>
          <a href="#/keo/moi/anh" class="btn sm blue" style="width:96px;padding:0 8px" aria-label="Tiếp tục kiểm tra ảnh">Tiếp tục
            <span class="badge" id="cnt" ${photoCount(d) ? '' : 'hidden'}>${photoCount(d)}</span></a>
        </div>
        <div class="thumbs" id="thumbs">${b.photos.map((p) => `<img src="${p.url}" alt="">`).join('')}</div>
      </div>
      <canvas id="cv" hidden></canvas>
    </div>`;
  },
  enter: async () => {
    const ph = $('#ph'), vid = $('#vid');
    try {
      camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1440 } }, audio: false });
      vid.srcObject = camStream;
      await vid.play().catch(() => {});
      ph.hidden = true;
      const tr = camStream.getVideoTracks()[0];
      const caps = tr.getCapabilities ? tr.getCapabilities() : {};
      if (!caps.torch) $('#flashBtn').hidden = true;
    } catch (e) {
      ph.innerHTML = `${mascot('gucroi', 'width:96px')}Chưa mở được máy ảnh.<br>Bấm <b>Thư viện</b> để chọn hoặc chụp ảnh bill nhé.`;
      const sl = $('#vf .scanline'); if (sl) sl.hidden = true;
      $('#flashBtn').hidden = true;
    }
  },
  leave: () => { if (camStream) camStream.getTracks().forEach((t) => t.stop()); camStream = null; },
  act: {
    exit: async () => {
      const d = App.draft;
      if (d && photoCount(d) && !(await confirmSheet('Bỏ kèo đang chụp?', 'Các ảnh vừa chụp sẽ bị xóa.', 'Bỏ kèo', true))) return;
      if (d && d.manual && d.billId) await dropIfEmpty(d.billId);
      App.draft = null; go('#/');
    },
    flash: async (el) => {
      const tr = camStream && camStream.getVideoTracks()[0];
      if (!tr) return;
      el.dataset.on = el.dataset.on ? '' : '1';
      await tr.applyConstraints({ advanced: [{ torch: !!el.dataset.on }] }).catch(() => toast('Máy này không bật được đèn', true));
      el.style.background = el.dataset.on ? 'var(--yellow)' : '#fff';
    },
    shoot: async () => {
      const vid = $('#vid');
      if (!camStream || !vid.videoWidth) return toast('Máy ảnh chưa sẵn sàng, dùng Thư viện nhé', true);
      const cv = $('#cv');
      const scale = Math.min(1, 1600 / Math.max(vid.videoWidth, vid.videoHeight));
      cv.width = Math.round(vid.videoWidth * scale); cv.height = Math.round(vid.videoHeight * scale);
      cv.getContext('2d').drawImage(vid, 0, 0, cv.width, cv.height);
      // đèn chớp trắng như máy ảnh thật
      const fl = document.createElement('i'); fl.className = 'camflash'; $('#vf').appendChild(fl);
      fl.addEventListener('animationend', () => fl.remove());
      haptic(15);
      const blob = await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.88));
      addPhotos([blob]);
    },
    pickFiles: async (el) => { const files = [...el.files]; el.value = ''; if (files.length) addPhotos(await Promise.all(files.map(shrink))); },
    manual: async () => {
      const d = ensureDraft();
      if (d.billId && d.manual) return go(`#/keo/${d.billId}/mon`); // quay lại kèo nhập tay đang làm, không tạo thêm kèo trống
      busy(true, 'Đang tạo kèo nhập tay', '', 'lennao');
      try {
        const b = await api('/api/bills', { method: 'POST', body: new FormData() });
        if (d.billId) api(`/api/bills/${d.billId}`, { method: 'DELETE' }).catch(() => {}); // bỏ bản AI đã đọc từ ảnh
        d.billId = b.id; d.manual = true;
        go(`#/keo/${b.id}/mon`);
      } finally { busy(false); }
    },
  },
};
function addPhotos(blobs) {
  const d = App.draft, b = d.bills[d.sel];
  d.dirty = true;
  for (const blob of blobs) {
    const ph = { blob, url: URL.createObjectURL(blob) };
    if (d.retake) {
      const [bi, pi] = d.retake.split('-').map(Number);
      const old = d.bills[bi] && d.bills[bi].photos[pi];
      if (old) { URL.revokeObjectURL(old.url); d.bills[bi].photos[pi] = ph; }
      d.retake = null;
      toast('Đã chụp lại ảnh'); go('#/keo/moi/anh'); return;
    }
    b.photos.push(ph);
  }
  const cnt = $('#cnt'); if (cnt) { cnt.hidden = false; cnt.textContent = photoCount(d); cnt.classList.remove('bump'); void cnt.offsetWidth; cnt.classList.add('bump'); }
  const th = $('#thumbs'); if (th) { th.innerHTML = b.photos.map((p) => `<img src="${p.url}" alt="">`).join(''); th.scrollLeft = th.scrollWidth; }
}
async function shrink(file) {
  // giảm ảnh lớn xuống ~1600px để tải lên nhanh
  try {
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    if (k >= 1 && file.size < 1.5e6 && file.type === 'image/jpeg') return file;
    const cv = document.createElement('canvas');
    cv.width = Math.round(bmp.width * k); cv.height = Math.round(bmp.height * k);
    cv.getContext('2d').drawImage(bmp, 0, 0, cv.width, cv.height);
    return await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.88));
  } catch (e) { return file; }
}

// ---------- 2b. kiểm tra ảnh bill ----------
S.photos = {
  load: async () => { ensureDraft(); return null; },
  view: () => {
    const d = App.draft;
    const n = photoCount(d), nb = d.bills.filter((b) => b.photos.length).length;
    const tints = ['#FFC530', '#9CC8FF', '#FFB3C7', '#A8E6C9', '#FFD9A8'];
    return `<div class="screen with-bar">
      ${topBar('Kiểm tra ảnh', '#/keo/moi/chup', 'Bước 1/3')}
      <div class="pad stack">
        ${bubble(n ? `Mình thấy <b>${nb} bill · ${n} ảnh</b>. Ảnh nào chụp sai thì bấm ✕ để xóa, hoặc ⟳ để chụp lại nha!` : 'Chưa có ảnh nào. Chọn một bill rồi bấm <b>Thêm ảnh</b> nhé.')}
        ${d.bills.map((b, bi) => `<div class="card flat" style="${bi === d.sel ? 'border-width:3px;box-shadow:0 4px 0 var(--ink)' : ''}">
          <div class="row" style="padding-bottom:8px">
            <span class="tile" style="width:34px;height:34px;border-radius:10px;background:${tints[bi % 5]}">${bi + 1}</span>
            <span class="grow col"><b class="d" style="font-size:18px">${esc(b.name)}</b><span class="small muted">${b.photos.length} ảnh</span></span>
            ${bi === d.sel ? '<span class="chip big Y">Đang chọn</span>' : `<button class="btn xs" data-act="sel" data-i="${bi}">Chọn</button>`}
          </div>
          ${b.photos.length ? `<div class="photos">${b.photos.map((p, pi) => `<div class="photo"><img src="${p.url}" alt="Ảnh ${pi + 1} của ${esc(b.name)}">
            <button class="x" data-act="rm" data-b="${bi}" data-p="${pi}" aria-label="Xóa ảnh ${pi + 1}">${ico('x', 14, 3)}</button>
            <a class="re" href="#/keo/moi/chup?bill=${bi}&re=${bi}-${pi}" aria-label="Chụp lại ảnh ${pi + 1}">${ico('redo', 14, 3)}</a>
            <span class="lbl">Ảnh ${pi + 1}${b.photos.length > 1 ? (pi === 0 ? ' · phần đầu' : pi === b.photos.length - 1 ? ' · phần cuối' : '') : ' · cả bill'}</span></div>`).join('')}</div>`
          : `<div class="empty dash-top">Chưa có ảnh nào. Chọn bill này rồi bấm "Thêm ảnh" bên dưới nha.</div>`}
        </div>`).join('')}
        <div class="row">
          <a class="btn sm grow" style="font-size:clamp(13px,3.8vw,16px);gap:6px;padding:0 10px" href="#/keo/moi/chup?bill=${d.sel}">${ico('plus', 18, 3)}Thêm ảnh vào ${esc(d.bills[d.sel].name)}</a>
          <a class="btn sm grow" style="background:var(--yellow-l);font-size:clamp(13px,3.8vw,16px);gap:6px;padding:0 10px" href="#/keo/moi/chup?bill=new">${ico('plus', 18, 3)}Thêm bill mới</a>
        </div>
      </div>
      <div class="actbar"><button class="btn blue full shine" data-act="confirm" ${n ? '' : 'disabled'}>${ico('check', 22, 3)}Xác nhận bill</button></div>
    </div>`;
  },
  act: {
    sel: (el) => { App.draft.sel = +el.dataset.i; draw(); },
    rm: (el) => {
      App.draft.dirty = true;
      const b = App.draft.bills[+el.dataset.b];
      const [p] = b.photos.splice(+el.dataset.p, 1);
      if (p) URL.revokeObjectURL(p.url);
      if (!b.photos.length && App.draft.bills.length > 1) {
        App.draft.bills.splice(+el.dataset.b, 1);
        App.draft.bills.forEach((x, i) => { x.name = `Bill ${i + 1}`; });
        App.draft.sel = 0;
      }
      draw();
    },
    confirm: async () => {
      const d = App.draft;
      if (d.billId && !d.dirty && !d.manual) return go(`#/keo/${d.billId}/mon`); // ảnh không đổi: dùng lại kết quả AI đã đọc
      const fd = new FormData(), order = [];
      d.bills.forEach((b, bi) => b.photos.forEach((p, pi) => { fd.append('image', p.blob, `bill${bi}_${pi}.jpg`); order.push(bi); }));
      fd.append('bill_of', order.join(','));
      busy(true, 'AI đang soi bill', `${photoCount(d)} ảnh · thường mất 5 đến 15 giây`, 'scan', ['Đọc ảnh bill', 'Tìm tên món và giá', 'Cộng phí phục vụ, VAT']);
      try {
        const b = await api('/api/bills', { method: 'POST', body: fd });
        if (d.billId) api(`/api/bills/${d.billId}`, { method: 'DELETE' }).catch(() => {}); // bỏ bản đọc cũ
        d.billId = b.id; d.dirty = false; d.manual = false;
        go(`#/keo/${b.id}/mon`);
      } finally { busy(false); }
    },
  },
};

// ---------- 2c. kiểm tra món AI đọc được ----------
const sumItems = (r) => r.items.reduce((s, it) => s + (+it.total || 0), 0);
const extrasOf = (r) => (+r.vat || 0) + (+r.service_fee || 0) - (+r.discount || 0);
/** Số lượng: món tính theo ký có số lẻ, hiện kiểu Việt "2,03". */
const fmtQty = (q) => { const n = +q || 1; return Number.isInteger(n) ? String(n) : String(+n.toFixed(3)).replace('.', ','); };
/** Tiền mình tính lệch tổng in trên bill bao nhiêu (dương = tính dư). 0 khi không có tổng in hoặc chưa có món. */
const offBy = (r) => (r.total == null || !r.items.length ? 0 : sumItems(r) + extrasOf(r) - r.total);
function feeLabel(r) {
  const sub = sumItems(r), fee = +r.service_fee || 0, vat = +r.vat || 0;
  const pct = (part, base, word) => {
    const x = (part * 100) / (base || 1), k = Math.round(x * 2) / 2;
    return k > 0 && Math.abs(x - k) < 0.05 ? `${word} ${String(k).replace('.', ',')}%` : word;
  };
  const parts = [];
  if (fee) parts.push(pct(fee, sub, 'Phí'));
  if (vat) parts.push(pct(vat, sub + fee, 'VAT'));
  if (+r.discount) parts.push('giảm giá');
  return parts.length ? parts.join(' + ') : 'Không có phí';
}
S.items = {
  load: async (p) => {
    const bill = await api(`/api/bills/${p.id}`);
    if (bill.status === 'requested') { setTimeout(() => go(`#/keo/${p.id}/theo-doi`)); throw new Error('Kèo này đã gửi link rồi'); }
    return bill;
  },
  enter: () => {
    App.st.bills = App.data.bills.map((b) => ({ name: b.name, receipt: JSON.parse(JSON.stringify(b.receipt)) }));
    if (!App.st.bills.some((b) => b.receipt.items.length)) App.st.editing = { bi: 0, ii: -1 };
    draw();
  },
  after: () => { App.st.flash = null; },
  view: (bill, st) => {
    if (!st.bills) return '<div class="screen"></div>';
    const all = st.bills.flatMap((b) => b.receipt.items);
    const grand = st.bills.reduce((s, b) => s + sumItems(b.receipt) + extrasOf(b.receipt), 0);
    const tints = ['#FFC530', '#9CC8FF', '#FFB3C7', '#A8E6C9', '#FFD9A8'];
    const manual = !(bill.bills || []).some((b) => (b.images || []).length);
    const mine = App.draft && App.draft.billId === bill.id; // vừa đi từ màn chụp bill sang
    const back = !mine ? '#/' : manual ? '#/keo/moi/chup' : '#/keo/moi/anh'; // nhập tay thì về khung chụp, có ảnh thì về màn kiểm tra ảnh
    const editor = (bi, ii, it) => `<div class="editbox">
      <div class="row" style="gap:6px">
        <input class="input grow" id="e_name" value="${esc(it.name)}" placeholder="Tên món" aria-label="Tên món">
        <span class="qty"><button type="button" data-act="qty" data-d="-1" aria-label="Bớt 1">−</button><b id="e_qty" data-q="${+it.qty || 1}">${fmtQty(it.qty)}</b><button type="button" data-act="qty" data-d="1" aria-label="Thêm 1">+</button></span>
        <input class="input" id="e_price" style="width:96px;text-align:right" inputmode="numeric" value="${it.total ? plainMoney(it.total) : ''}" placeholder="Thành tiền" aria-label="Thành tiền">
      </div>
      <div class="row" style="justify-content:flex-end;gap:6px">
        ${ii >= 0 ? `<button class="btn xs" style="color:var(--red-t)" data-act="del">Xóa món</button>` : `<button class="btn xs" data-act="cancel">Thôi</button>`}
        <button class="btn xs blue" data-act="save">Lưu</button>
      </div></div>`;
    return `<div class="screen with-bar">
      ${topBar('Kiểm tra món', '', 'Bước 1/3')}
      <div class="pad stack" style="gap:12px">
        ${bubble(manual ? 'Kèo nhập tay: thêm từng món và thành tiền giúp mình nha!' : `Mình đọc được <b>${all.length} món</b> từ <b>${st.bills.length} bill</b>. Chỗ nào sai thì bấm nút bút chì để sửa giúp mình nha!`)}
        ${st.bills.map((b, bi) => {
          const r = b.receipt, sub = sumItems(r), ex = extrasOf(r), off = offBy(r);
          return `<div class="card flat" style="padding:10px 14px">
          <div class="row" style="padding-bottom:6px;border-bottom:2px dashed var(--line2)">
            <span class="tile" style="width:30px;height:30px;border-radius:9px;border-width:2px;font-size:15px;background:${tints[bi % 5]}">${bi + 1}</span>
            <span class="grow d" style="font-size:18px">${esc(b.name)}${r.store ? ` · ${esc(r.store)}` : ''}</span>
            <span class="small muted" style="font-weight:700">${r.items.length} món</span>
          </div>
          <div class="col" style="padding-top:4px">
            ${r.items.map((it, ii) => (st.editing && st.editing.bi === bi && st.editing.ii === ii) ? editor(bi, ii, it) : `<div class="item ${it.confidence != null && it.confidence < 0.7 ? 'unsure' : ''} ${st.flash === bi + '-' + ii ? 'flash' : ''}">
              <div class="grow col"><span style="font-size:14px;font-weight:700">${esc(it.name)} <span class="muted" style="font-weight:600">×${fmtQty(it.qty)}</span></span>
              ${it.confidence != null && it.confidence < 0.7 ? '<span class="chip Y" style="align-self:flex-start;margin-top:2px;font-weight:800">AI chưa chắc, xem lại nha</span>' : ''}</div>
              <span class="money" style="font-size:16px">${money(it.total)}</span>
              <button class="iconbtn sm" data-act="edit" data-b="${bi}" data-i="${ii}" aria-label="Sửa ${esc(it.name)}">${ico('pen', 16)}</button>
            </div>`).join('')}
            ${st.editing && st.editing.bi === bi && st.editing.ii === -1 ? editor(bi, -1, { name: '', qty: 1, total: 0 }) : `<button class="linkbtn" style="text-align:left;padding:8px 0" data-act="add" data-b="${bi}">+ Thêm món AI bỏ sót</button>`}
          </div>
          <div style="border-top:2px dashed var(--line2);padding-top:6px;font-size:13px">
            <div class="row" style="justify-content:space-between"><span class="muted">Tạm tính ${plainMoney(sub)} · ${feeLabel(r)}</span><b>${ex >= 0 ? '' : '−'}${money(Math.abs(ex))}</b></div>
            <div class="row" style="justify-content:space-between;margin-top:2px"><b>Tổng ${esc(b.name)}</b><span class="money" style="font-size:20px">${money(sub + ex)}</span></div>
            ${off ? `<div class="offby" style="margin-top:8px;background:var(--warn-bg);border:2px solid var(--ink);border-radius:12px;padding:8px 10px;line-height:1.4">
              Bill in tổng <b>${money(r.total)}</b>, mình tính ra <b>${money(sub + ex)}</b>, lệch ${money(Math.abs(off))}.
              ${off > 0 && off === +r.vat ? 'Có thể giá trên bill đã gồm VAT, không cần cộng thêm.'
                : off > 0 ? 'Có thể bill còn khoản giảm (giảm thuế, bớt tiền lẻ...) mình chưa cộng.' : 'Có thể mình đọc thiếu món hoặc thiếu phí, xem lại giúp mình nha.'}
              <div class="row" style="gap:6px;margin-top:6px;justify-content:flex-end">
                <button class="btn xs" data-act="keepsum" data-b="${bi}">Giữ số mình tính</button>
                <button class="btn xs blue" data-act="fit" data-b="${bi}">Dùng tổng trên bill</button>
              </div></div>` : ''}
          </div></div>`;
        }).join('')}
        <div class="totalbar" style="margin-bottom:4px"><span class="grow col"><b>Cả kèo</b><span class="small" style="color:#D5DDF0">${st.bills.length} bill · ${all.length} món</span></span><span class="money" style="font-size:26px;color:var(--yellow)">${money(grand)}</span></div>
        <button class="linkbtn" style="align-self:center;color:var(--red-t)" data-act="drop">${ico('x', 14, 3)} Bỏ kèo này</button>
      </div>
      <div class="actbar">
        <a class="btn" href="${back}" style="padding:0 14px">Quay lại</a>
        <button class="btn yellow grow shine" data-act="next" ${all.length ? '' : 'disabled'}>Tiếp: chia bill${ico('right', 20, 3)}</button>
      </div>
    </div>`;
  },
  act: {
    edit: (el) => { App.st.editing = { bi: +el.dataset.b, ii: +el.dataset.i }; draw(); },
    drop: async () => {
      if (!(await confirmSheet('Bỏ kèo này?', 'Kèo đang làm dở sẽ bị xóa, chưa ai nhận được gì.', 'Bỏ kèo', true))) return;
      await api(`/api/bills/${App.data.id}`, { method: 'DELETE' });
      App.draft = null; toast('Đã bỏ kèo'); go('#/');
    },
    add: (el) => { App.st.editing = { bi: +el.dataset.b, ii: -1 }; draw(); setTimeout(() => $('#e_name') && $('#e_name').focus(), 30); },
    cancel: () => { App.st.editing = null; draw(); },
    qty: (el) => {
      const q = $('#e_qty'), cur = +q.dataset.q || 1;
      const next = Math.round((cur + +el.dataset.d) * 1000) / 1000;
      const v = next > 0 ? next : cur; // món cân ký 1,5 bớt còn 0,5 được, nhưng không xuống 0
      q.dataset.q = v; q.textContent = fmtQty(v);
    },
    // lệch tổng in trên bill: lệch đúng bằng VAT/phí thì giá đã gồm sẵn, bỏ ra; còn lại ghi phần chênh vào
    // giảm giá (tính dư) hoặc phí (tính thiếu) để khớp số quán thu
    fit: async (el) => {
      const r = App.st.bills[+el.dataset.b].receipt, off = offBy(r);
      if (off > 0 && off === +r.vat) r.vat = 0;
      else if (off > 0 && off === +r.service_fee) r.service_fee = 0;
      else if (off > 0) r.discount = (+r.discount || 0) + off;
      else r.service_fee = (+r.service_fee || 0) - off;
      await saveReceipt();
    },
    keepsum: async (el) => {
      const r = App.st.bills[+el.dataset.b].receipt;
      r.total = sumItems(r) + extrasOf(r);
      await saveReceipt();
    },
    save: async () => {
      const { bi, ii } = App.st.editing;
      const name = $('#e_name').value.trim();
      const total = +($('#e_price').value.replace(/\D/g, '')) || 0;
      if (!name || !total) return toast('Nhập tên món và thành tiền nha', true);
      const it = { name, qty: +$('#e_qty').dataset.q || 1, total, confidence: 1 };
      const items = App.st.bills[bi].receipt.items;
      if (ii >= 0) items[ii] = it; else items.push(it);
      App.st.flash = `${bi}-${ii >= 0 ? ii : items.length - 1}`;
      App.st.editing = null;
      await saveReceipt();
    },
    del: async () => {
      const { bi, ii } = App.st.editing;
      App.st.bills[bi].receipt.items.splice(ii, 1);
      App.st.editing = null;
      await saveReceipt();
    },
    next: async () => {
      if (App.st.editing) return toast('Bấm Lưu món đang sửa trước nha', true);
      go(`#/keo/${App.data.id}/nguoi`);
    },
  },
};
async function saveReceipt() {
  // giữ nguyên tổng in trên bill để còn so: sửa món đúng thì hai số khớp, chưa khớp thì màn này nhắc
  const bills = App.st.bills.map((b) => ({ ...b.receipt }));
  App.data = await put(`/api/bills/${App.data.id}/receipt`, { bills, names: App.st.bills.map((b) => b.name) });
  draw();
  toast('Đã lưu');
}

// ---------- 2d. ai đi kèo này? ----------
S.people = {
  load: async (p) => {
    const [bill, groups, friends] = await Promise.all([api(`/api/bills/${p.id}`), api('/api/groups'), api('/api/friends')]);
    return { bill, groups, friends: friends.friends };
  },
  enter: () => {
    const { bill, groups } = App.data, st = App.st, me = App.me.username;
    const users = Object.values(bill.people || {}).filter((u) => u && u !== me);
    st.guests = Object.entries(bill.guests || {}).map(([name, g]) => ({ name: name.replace(/ \(khách.*\)$/, ''), phone: g.phone || '' }));
    if (users.length || st.guests.length) { st.sel = new Set(users); st.group = (bill.group && bill.group.id) || null; }
    else {
      const gid = (App.draft && App.draft.groupId) || (groups[0] && groups[0].id);
      const g = groups.find((x) => x.id === gid);
      st.group = g ? g.id : null;
      st.sel = new Set(g ? g.members.map((m) => m.username).filter((u) => u !== me) : []);
    }
    st.q = '';
    draw();
  },
  view: (d, st) => {
    if (!st.sel) return '<div class="screen"></div>';
    const me = App.me.username;
    const names = {};
    d.groups.forEach((g) => g.members.forEach((m) => { names[m.username] = m.display; }));
    d.friends.forEach((f) => { names[f.username] = f.display; });
    const g = d.groups.find((x) => x.id === st.group);
    const whole = g && g.members.filter((m) => m.username !== me).every((m) => st.sel.has(m.username)) && [...st.sel].every((u) => g.members.some((m) => m.username === u));
    const total = st.sel.size + st.guests.length + 1;
    const pool = [...new Map([...d.groups.flatMap((x) => x.members).filter((m) => m.username !== me).map((m) => [m.username, m]), ...d.friends.map((f) => [f.username, f])]).values()];
    const q = st.q.toLowerCase();
    const shown = pool.filter((f) => !q || f.display.toLowerCase().includes(q) || f.username.includes(q) || (f.phone || '').replace(/\D/g, '').includes(q.replace(/\D/g, '') || '§'));
    return `<div class="screen with-bar">
      ${topBar('Ai đi kèo này?', '', 'Bước 2/3')}
      <div class="pad stack" style="gap:12px">
        ${bubble('Kèo này có ai? Chọn <b>cả nhóm</b> cho nhanh, hoặc tích <b>từng bạn</b> bên dưới nha!')}
        ${d.groups.length ? `<div class="sec-title"><h2>Chọn nhóm</h2></div>
        ${d.groups.map((x) => `<button class="card flat row" style="width:100%;text-align:left;${st.group === x.id ? 'border-width:3px;box-shadow:0 4px 0 var(--ink);background:#fff' : ''}" data-act="pickGroup" data-id="${x.id}" aria-pressed="${st.group === x.id}">
          <span class="tile" style="width:50px;height:50px;background:var(--yellow-l)"><img src="${stk(x.icon || 'lennao')}" alt=""></span>
          <span class="grow col"><b class="d" style="font-size:17px">${esc(x.name)}</b><span class="small muted nowrap">${x.members.length} người · ${esc(x.members.map((m) => m.display).join(', '))}</span></span>
          <span class="radio ${st.group === x.id ? 'on' : ''}"></span></button>`).join('')}` : ''}
        <div class="card yellow" style="box-shadow:none;border-width:2.5px">
          <div class="row" style="justify-content:space-between"><b class="d" style="font-size:18px">Đi kèo này (${total} người)</b><span class="small" style="font-weight:700;color:var(--on-y)">${whole ? 'Chọn cả nhóm' : 'Tự chọn từng bạn'}</span></div>
          <div class="row" style="flex-wrap:wrap;gap:6px;margin-top:8px">
            <span class="chip big">${av(App.me.display, 'xs')} Bạn</span>
            ${[...st.sel].map((u) => `<span class="chip big ${st.bumpAll ? 'pop' : ''}" data-pop="${u}">${av(names[u] || u, 'xs')} ${esc(names[u] || u)}</span>`).join('')}
            ${st.guests.map((x, i) => `<span class="chip big ${st.newGuest && i === st.guests.length - 1 ? 'pop' : ''}" style="background:#fff">${av(x.name, 'xs')} ${esc(x.name)} · chưa dùng app <button class="linkbtn" data-act="rmGuest" data-i="${i}" aria-label="Bỏ ${esc(x.name)}" style="color:var(--red-t)">✕</button></span>`).join('')}
          </div>
        </div>
        <div class="sec-title"><h2>Hoặc chọn từng bạn</h2></div>
        <input class="input" placeholder="Tìm tên hoặc số điện thoại" aria-label="Tìm bạn tham gia kèo" value="${esc(st.q)}" data-in="search" id="pq">
        <div class="card flat" style="padding:4px 14px">
          ${shown.length ? shown.map((f, i) => `<button class="row" style="width:100%;background:none;border:none;padding:9px 0;text-align:left;${i ? 'border-top:2px dashed var(--line2)' : ''}" data-act="toggle" data-u="${f.username}" aria-pressed="${st.sel.has(f.username)}">
            ${av(f.display, 'sm')}<span class="grow col"><b style="font-size:14px">${esc(f.display)}</b><span class="small muted">${esc(f.phone || '@' + f.username)}</span></span>
            <span class="check ${st.sel.has(f.username) ? 'on' : ''}">${st.sel.has(f.username) ? ico('check', 16, 3.2) : ''}</span></button>`).join('') : '<div class="empty">Không tìm thấy bạn nào</div>'}
        </div>
        <button class="btn sm full" style="border-style:dashed;box-shadow:none" data-act="guest">${ico('plus', 18, 3)}Thêm người chưa dùng app (gửi link)</button>
      </div>
      <div class="actbar">
        <a class="btn" href="#/keo/${d.bill.id}/mon" style="padding:0 14px">Quay lại</a>
        <button class="btn blue grow shine" data-act="next" ${total >= 2 ? '' : 'disabled'}>${ico('mic', 20, 2.5)}Nói cách chia<span class="badge ${st.bump ? 'bump' : ''}" style="background:var(--yellow);color:var(--ink)">${total}</span></button>
      </div>
    </div>`;
  },
  after: () => {
    const q = $('#pq'); if (q && App.st.focusQ) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); }
    App.st.bump = App.st.bumpAll = App.st.newGuest = false; // hiệu ứng nảy chỉ chạy một lần
  },
  act: {
    pickGroup: (el) => {
      const g = App.data.groups.find((x) => x.id === el.dataset.id);
      App.st.group = g.id;
      App.st.sel = new Set(g.members.map((m) => m.username).filter((u) => u !== App.me.username));
      App.st.bump = true; App.st.bumpAll = true;
      App.st.focusQ = false; draw();
    },
    toggle: (el) => {
      const u = el.dataset.u, s = App.st.sel;
      if (s.has(u)) s.delete(u); else s.add(u);
      const g = App.data.groups.find((x) => x.id === App.st.group);
      if (g && ![...s].every((x) => g.members.some((m) => m.username === x))) App.st.group = null;
      App.st.bump = true;
      App.st.focusQ = false; draw();
    },
    search: (el) => { App.st.q = el.value; App.st.focusQ = true; draw(); },
    rmGuest: (el) => { App.st.guests.splice(+el.dataset.i, 1); draw(); },
    guest: () => sheet(`<h2>Thêm người chưa dùng app</h2><p class="muted" style="margin:0">Họ sẽ nhận link trả tiền (mở bằng trình duyệt, không cần cài app).</p>
      <label class="field">Tên<input class="input" id="gn" placeholder="vd: Tú"></label>
      <label class="field">Số điện thoại (không bắt buộc)<input class="input" id="gp" type="tel" inputmode="tel" placeholder="0901 234 567"></label>
      <button class="btn yellow" data-act="addGuest">Thêm vào kèo</button>`, {
      addGuest: () => {
        const name = $('#gn').value.trim();
        if (!name) return toast('Nhập tên giúp mình nha', true);
        App.st.guests.push({ name, phone: $('#gp').value.trim() });
        App.st.newGuest = true; App.st.bump = true;
        closeSheet(); draw();
      },
    }),
    next: async () => {
      const st = App.st;
      await put(`/api/bills/${App.data.bill.id}/people`, { group_id: st.group, usernames: [...st.sel], guests: st.guests });
      go(`#/keo/${App.data.bill.id}/cach-chia`);
    },
  },
};

// ---------- 3. nói cách chia ----------
let rec = null;
// Micro: xin một lần cho cả màn nói rồi dùng lại cho mọi lần giữ nút. Máy hỏi quyền mỗi lần mở micro
// (Xiaomi "Luôn hỏi", Chrome "Chỉ lần này", app trên màn hình chính của iPhone) thì giữ để nói vẫn chạy:
// hộp hỏi quyền hiện ra bắt buộc phải thả tay, nên nếu mỗi lần giữ lại xin micro mới thì không bao giờ ghi được.
let micStream = null, micPending = null, micIdle = null;
const micLive = () => !!micStream && micStream.getAudioTracks().some((t) => t.readyState === 'live');
function micRelease() {
  clearTimeout(micIdle);
  if (micStream) micStream.getTracks().forEach((t) => t.stop());
  micStream = null;
}
// không ghi gì trong 45 giây thì trả micro (đèn báo micro của máy tắt), cần thì giữ nút để mở lại
function micKeep() { clearTimeout(micIdle); micIdle = setTimeout(() => { if (!App.st.recording) micRelease(); }, 45000); }
function micGet() {
  if (micLive()) return Promise.resolve(micStream);
  if (!micPending) {
    micPending = navigator.mediaDevices.getUserMedia({ audio: true })
      .then((s) => { micStream = s; return s; })
      .finally(() => { micPending = null; });
  }
  return micPending;
}
// rời app (chuyển app khác, tắt màn hình) thì trả micro ngay
document.addEventListener('visibilitychange', () => { if (document.hidden && !App.st.recording) micRelease(); });
function micError(e) {
  const n = (e && e.name) || '';
  if (n === 'NotAllowedError' || n === 'SecurityError') return micHelp();
  if (n === 'NotReadableError' || n === 'AbortError' || n === 'TrackStartError') return toast('Micro đang bị app khác dùng (cuộc gọi, ghi âm...). Tắt app đó rồi giữ lại nha', true);
  if (n === 'NotFoundError' || n === 'OverconstrainedError') return toast('Máy chưa có micro dùng được. Bấm "Gõ chữ" để nhập cách chia nha', true);
  return toast(`Chưa mở được micro${n ? ` (${n})` : ''}. Thử lại hoặc bấm "Gõ chữ" nha`, true);
}
function micHelp() {
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const steps = ios
    ? `<li>Mở <b>Cài đặt</b> của iPhone → <b>Safari</b> → <b>Micrô</b> → chọn <b>Cho phép</b>.</li>
       <li>Quay lại app, giữ nút đỏ và bấm <b>Cho phép</b> khi được hỏi.</li>`
    : `<li>Trong Chrome: <b>⋮</b> → <b>Cài đặt</b> → <b>Cài đặt trang web</b> → <b>Micrô</b> → chọn <b>${esc(location.host)}</b> → <b>Cho phép</b>.</li>
       <li>Nếu điện thoại hỏi mỗi lần: <b>Cài đặt</b> điện thoại → <b>Ứng dụng</b> → <b>Chrome</b> → <b>Quyền</b> → <b>Micrô</b> → <b>Chỉ cho phép khi đang dùng ứng dụng</b>.</li>`;
  sheet(`<h2>Micro đang bị chặn</h2>
    <p class="small muted" style="margin:0">AI bao? cần micro để nghe bạn nói cách chia. Mở lại quyền như sau:</p>
    <ol class="small" style="margin:0;padding-left:20px;display:flex;flex-direction:column;gap:6px">${steps}</ol>
    <button class="btn yellow" data-act="typeNow">Gõ cách chia thay vì nói</button>`, {
    typeNow: () => { closeSheet(); S.voice.act.type(); },
  });
}
function markNames(text, names) {
  let h = esc(text);
  [...names].sort((a, b) => b.length - a.length).forEach((n) => {
    const e = esc(n).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    h = h.replace(new RegExp(`(^|[^\\p{L}])(${e})(?![\\p{L}])`, 'giu'), '$1<mark>$2</mark>');
  });
  return h;
}
// ---------- "Mình hiểu vậy nè": từng bill, mỗi món một dòng: tên món · ai trả món đó · mỗi người bao nhiêu ----------
const gcd = (a, b) => (b ? gcd(b, a % b) : a);
// món nào ai chia, mỗi người mấy phần (đổi share_num/share_den về số phần nguyên: ⅔ và ⅓ thành 2 và 1)
function itemShares(b) {
  const items = (b.receipt && b.receipt.items) || [], det = (b.result && b.result.details) || {};
  const rows = items.map((it, i) => ({ it, i, who: [] }));
  b.members.forEach((m) => ((det[m] && det[m].lines) || []).forEach((l) => {
    if (rows[l.index]) rows[l.index].who.push({ m, num: l.share_num, den: l.share_den, amt: l.amount });
  }));
  rows.forEach((r) => {
    const lcm = r.who.reduce((a, w) => (a * w.den) / gcd(a, w.den), 1);
    r.who.forEach((w) => { w.parts = (w.num * lcm) / w.den; });
    const g = r.who.reduce((a, w) => gcd(a, w.parts), 0) || 1;
    r.who.forEach((w) => { w.parts /= g; });
    r.parts = r.who.reduce((s, w) => s + w.parts, 0);
    r.even = r.who.every((w) => w.parts === r.who[0].parts);
  });
  return rows;
}
// avatar những người trả món, xếp chồng; nhóm đông thì hiện 4 người rồi "+N".
// Chia không đều thì avatar đứng tách nhau, ai chịu nhiều phần hơn có chữ ×2, ×3 ngay sau avatar
function avStack(r) {
  const max = r.even ? 5 : 3;
  const show = r.who.length > max ? r.who.slice(0, max - 1) : r.who, more = r.who.length - show.length;
  const label = r.who.map((w) => w.m + (r.even ? '' : ` ${w.parts} phần`)).join(', ');
  return `<span class="istack ${r.even ? '' : 'w'}" role="img" aria-label="${esc(label)}" title="${esc(label)}">${show.map((w) => `<span class="avw">${av(w.m, 'xs')}${!r.even && w.parts > 1 ? `<b class="avx">×${w.parts}</b>` : ''}</span>`).join('')}${more ? `<span class="av xs more">+${more}</span>` : ''}</span>`;
}
// bấm vào dòng nào (tên, avatar hay số tiền) cũng mở bảng sửa người trả món đó; món đã tự sửa có dấu bút
function itemRow(r, edited, flash) {
  const k = r.who.length, tot = +r.it.total || 0;
  // cột tiền là "mỗi người": một người trả cả món thì là giá món; chia không đều thì là tiền một phần
  const amt = !k ? '—' : r.even ? money(Math.round(tot / k)) : `${money(Math.round(tot / r.parts))}<small>/phần</small>`;
  const fx = flash === r.i ? ' flash' : '';
  return `<button class="imain${fx}" data-act="editItem" data-i="${r.i}" aria-label="${esc(`${r.it.name}: ${r.who.map((w) => w.m + (r.even ? '' : ` ${w.parts} phần`)).join(', ') || 'chưa ai trả'}. Bấm để sửa`)}">${edited.has(r.i) ? `<span class="ied" title="Bạn đã tự sửa món này">${ico('pen', 13, 2.6)}</span>` : ''}<span class="iname">${esc(r.it.name)}</span>${avStack(r)}</button><span class="iamt${fx}" data-act="editItem" data-i="${r.i}"><span>${amt}</span></span>`;
}
function billCards(b, flash) {
  const rcp = b.receipt || {}, parts = rcp.parts || [], rows = itemShares(b), edited = new Set(b.edited || []);
  // kèo nhiều bill: mỗi bill một thẻ, phí của bill nào ghi ở thẻ bill đó (giống cách tính tiền)
  const split = parts.length > 1 && rows.every((r) => r.it.bill != null && r.it.bill >= 0 && r.it.bill < parts.length);
  const groups = split ? parts.map((p, k) => ({ p, rows: rows.filter((r) => r.it.bill === k) })) : [{ p: rcp, rows }];
  return groups.map(({ p, rows: rs }, k) => {
    if (!rs.length) return '';
    const fee = (+p.vat || 0) + (+p.service_fee || 0), disc = +p.discount || 0;
    const foot = [fee ? `Phí, VAT <b>+${money(fee)}</b>` : '', disc ? `Giảm giá <b>−${money(disc)}</b>` : ''].filter(Boolean).join(' · ');
    return `<div class="card flat ibill">
      <div class="ihead"><b>Bill ${k + 1}${p.store ? ' · ' + esc(p.store) : ''}</b><span>· ${rs.length} món</span></div><span class="icol">mỗi người</span>
      ${rs.map((r) => itemRow(r, edited, flash)).join('')}
      ${foot ? `<div class="ifoot">${foot} <span>· chia theo phần ăn</span></div>` : ''}
    </div>`;
  }).join('');
}
// ---------- Chốt sổ: bấm vào một người để xem người đó trả những món nào ----------
function personDetail(det, isPayer, multi) {
  if (!det) return '<div class="dnote">Chưa có chi tiết cho kèo này</div>';
  const lines = det.lines || [];
  const fees = det.fees != null ? det.fees : Math.max(0, det.extras || 0), disc = det.discount || 0, rnd = det.rounding || 0;
  const x = [
    fees ? ['Phí phục vụ + VAT', '+' + money(fees)] : null,
    disc ? ['Giảm giá', '−' + money(disc)] : null,
    rnd ? ['Làm tròn', (rnd > 0 ? '+' : '−') + money(Math.abs(rnd))] : null,
  ].filter(Boolean);
  return `${isPayer ? '<div class="dnote">Bạn đã trả quán, đây là phần ăn của bạn nên không cần chuyển.</div>' : ''}
    ${lines.length ? lines.map((l) => `<div class="dl"><span class="dn">${multi && l.bill != null ? `<b class="dbill">B${l.bill + 1}</b>` : ''}${esc(l.name)}</span><span class="df">${l.share_den === 1 ? 'cả món' : `${l.share_num}/${l.share_den}`}</span><span class="da">${money(l.amount)}</span></div>`).join('') : '<div class="dnote">Không chia món nào</div>'}
    ${x.length ? `<div class="dx">${x.map(([n, v]) => `<div class="dl"><span class="dn">${n}</span><span class="da">${v}</span></div>`).join('')}</div>` : ''}`;
}
// Bảng "Ai trả món này?": tích chọn người, ai ăn nhiều hơn thì thêm phần; tiền mỗi người tính thử ngay khi bấm
function shareSheet(b, i) {
  const it = b.receipt.items[i], tot = +it.total || 0;
  const w = Object.fromEntries(itemShares(b)[i].who.map((x) => [x.m, x.parts])); // người đang trả món này -> số phần
  const chosen = () => b.members.filter((m) => w[m]);
  const view = () => {
    const sel = chosen(), all = sel.reduce((s2, m) => s2 + w[m], 0);
    return `<h2>Ai trả món này?</h2>
      <div class="row" style="gap:10px;margin-top:-6px"><b class="grow" style="font-size:15px;min-width:0;overflow-wrap:anywhere">${esc(it.name)}</b><span class="money" style="font-size:18px">${money(tot)}</span></div>
      <div class="row" style="gap:8px;flex-wrap:wrap"><button class="btn xs" data-act="all">Cả nhóm chia đều</button><button class="btn xs" data-act="me">Mình bao món này</button></div>
      <div class="card flat" style="padding:2px 12px">${b.members.map((m, k) => {
        const on = !!w[m];
        return `<div class="srow"${k ? ' style="border-top:2px dashed var(--line2)"' : ''}>
          <button class="row grow" data-act="tg" data-m="${esc(m)}" aria-pressed="${on}">
            <span class="check ${on ? 'on' : ''}">${on ? ico('check', 16, 3.2) : ''}</span>${av(m, 'sm')}
            <span class="grow col" style="min-width:0"><b style="font-size:14px;overflow-wrap:anywhere">${esc(m)}${m === b.payer ? ' (bạn)' : ''}</b>
              <span class="small ${on ? '' : 'muted'}" style="font-weight:700">${on ? money(Math.round((tot * w[m]) / all)) + (w[m] > 1 ? ` · ${w[m]} phần` : '') : 'Không trả món này'}</span></span>
          </button>
          ${on ? `<span class="qty"><button type="button" data-act="wt" data-m="${esc(m)}" data-d="-1" aria-label="Bớt một phần của ${esc(m)}" ${w[m] <= 1 ? 'disabled' : ''}>−</button><b aria-label="${w[m]} phần">${w[m]}</b><button type="button" data-act="wt" data-m="${esc(m)}" data-d="1" aria-label="Thêm một phần cho ${esc(m)}" ${w[m] >= 20 ? 'disabled' : ''}>+</button></span>` : ''}
        </div>`;
      }).join('')}</div>
      <p class="small muted" style="margin:0">Ai ăn nhiều hơn thì bấm <b>+</b> để thêm phần (2 phần là gấp đôi).</p>
      <button class="btn yellow" data-act="save" ${sel.length ? '' : 'disabled'}>${sel.length ? 'Lưu' : 'Chọn ít nhất 1 người'}</button>`;
  };
  // vẽ lại trong bảng đang mở (không đóng mở lại cả bảng), giữ chỗ cuộn và nút vừa bấm
  const paint = () => {
    const box = $('#sheet .sheet');
    if (!box) return;
    const top = box.scrollTop;
    box.innerHTML = view();
    box.scrollTop = top;
    const t = App.tapSel && box.querySelector(App.tapSel);
    if (t) { t.classList.add('tapped'); t.focus({ preventScroll: true }); }
  };
  sheet(view(), {
    tg: (el) => { const m = el.dataset.m; if (w[m]) delete w[m]; else w[m] = 1; haptic(6); paint(); },
    wt: (el) => { const m = el.dataset.m; w[m] = Math.max(1, Math.min(20, (w[m] || 1) + +el.dataset.d)); paint(); },
    all: () => { b.members.forEach((m) => { w[m] = 1; }); paint(); },
    me: () => { Object.keys(w).forEach((m) => { delete w[m]; }); w[b.payer] = 1; paint(); },
    save: async () => {
      const sel = chosen();
      App.data = await put(`/api/bills/${b.id}/items/${i}/share`, { participants: sel, weights: Object.fromEntries(sel.map((m) => [m, w[m]])) });
      closeSheet();
      App.st.flash = i; draw();
      toast(`Đã sửa ${shortName(it.name)}`);
    },
  });
}
S.voice = {
  load: async (p) => api(`/api/bills/${p.id}`),
  enter: async () => {
    const b = App.data;
    if (!b.result && b.members.length >= 2) {
      App.st.splitting = true; draw();
      try { App.data = await post(`/api/bills/${b.id}/split`, { utterance: b.utterance || 'chia đều' }); App.st.fresh = true; } catch (e) { toast(e.message, true); }
      App.st.splitting = false; draw();
    }
  },
  leave: () => {
    if (rec) { rec.onstop = null; try { rec.stop(); } catch (e) { /* bỏ qua */ } rec = null; } // rời màn giữa chừng: bỏ đoạn đang ghi
    clearInterval(App.st.tick); App.st.recording = false;
    micRelease();
  },
  view: (b, st) => {
    const said = b.utterance && b.utterance.trim().toLowerCase() !== 'chia đều';
    const res = b.result, r0 = b.receipt || {};
    const incl = [(+r0.vat || 0) + (+r0.service_fee || 0) > 0 ? 'phí, VAT' : '', +r0.discount > 0 ? 'giảm giá' : ''].filter(Boolean).join(' và ');
    const wave = Array.from({ length: 30 }, (_, i) => `<i style="height:${8 + ((i * 37) % 22)}px;animation-delay:${(i % 7) * 0.08}s"></i>`).join('');
    return `<div class="screen with-bar">
      ${topBar('Nói cách chia', `#/keo/${b.id}/nguoi`, 'Bước 2/3')}
      <div class="pad stack" style="gap:14px">
        <div class="voice" id="vbox" style="margin-top:14px">
          ${mascot('dangnghe', 'position:absolute;right:-6px;top:-20px;width:90px;transform:rotate(6deg);z-index:1')}
          <div class="row" style="gap:8px"><span style="width:30px;height:30px;border-radius:15px;background:var(--red);border:2px solid #fff;display:flex;align-items:center;justify-content:center">${ico('mic', 16, 2.5)}</span>
            <b style="font-size:14px" id="vhead" data-idle="${said ? 'Bạn vừa nói' : 'Giữ nút micro rồi nói'}">${said ? 'Bạn vừa nói' : 'Giữ nút micro rồi nói'}</b><span class="small" id="vtime" style="color:#D5DDF0;margin-left:auto;margin-right:70px"></span></div>
          <div class="wave" style="margin-top:8px">${wave}</div>
          <q>${said ? markNames(b.utterance, b.members) : 'Ví dụ: <mark>Lẩu</mark> với bò chia đều. <mark>Nam</mark> không ăn tôm. <mark>Huy</mark> bao nước.'}</q>
        </div>
        ${b.status === 'needs_clarification' ? bubble(`<b>Mình chưa chắc chỗ này:</b><br>${b.questions.map(esc).join('<br>')}<br>Nói lại hoặc gõ lại cách chia giúp mình nha.`, 'warn') : ''}
        <div class="row" style="justify-content:space-between;align-items:baseline"><h2 class="d" style="margin:0;font-size:22px">Mình hiểu vậy nè</h2>
          <button class="linkbtn" data-act="type">${ico('keyboard', 16, 2.3)} Gõ chữ</button></div>
        ${st.splitting ? bubble('<span class="typing"><i></i><i></i><i></i></span> Mình đang hiểu cách chia...') : res ? (b.plan && b.plan.understanding ? bubble(`<b>Mình hiểu là:</b> ${esc(b.plan.understanding)}`) : '')
          + `<div class="small muted row" style="gap:6px;margin-top:-4px">${ico('pen', 14, 2.4)}<span>Chưa đúng món nào thì bấm vào món đó để chọn lại người trả.</span></div>`
          + `<div class="stack ${st.fresh ? 'fresh' : ''}" style="gap:12px">${billCards(b, st.flash)}</div>`
          + `<p class="small muted center" style="margin:0">Bấm <b>Chốt sổ</b> để xem mỗi người trả tổng bao nhiêu${incl ? ` (đã tính ${incl})` : ''}.</p>` : '<div class="empty">Giữ nút micro để nói cách chia nha</div>'}
      </div>
      <div class="actbar">
        <span class="col" style="align-items:center;gap:4px"><button class="mic" id="mic" aria-label="Giữ để nói">${ico('mic', 30, 2.5)}</button>
          <span class="small" id="miclbl" style="font-weight:800;white-space:nowrap">Giữ để nói</span></span>
        <button class="btn yellow grow shine ${st.fresh && b.status === 'ready' ? 'wiggle' : ''}" data-act="chot" style="height:66px;border-radius:20px;box-shadow:0 6px 0 var(--ink);gap:12px" ${st.splitting ? 'disabled' : ''}>
          <span style="width:42px;height:42px;border-radius:13px;background:var(--navy);color:var(--yellow);border:2.5px solid var(--ink);display:flex;align-items:center;justify-content:center;transform:rotate(-6deg);flex-shrink:0">${ico('ledger', 22, 2.3)}</span>
          <span class="col" style="align-items:flex-start;line-height:1"><span style="font-size:27px">Chốt sổ!</span><span style="font-family:var(--body);font-size:11px;font-weight:700">Tính tiền từng người</span></span>
        </button>
      </div>
    </div>`;
  },
  after: () => {
    App.st.fresh = false; // thẻ kết quả chỉ bật ra một lần sau mỗi lần chia
    App.st.flash = null; // món vừa sửa chỉ nháy sáng một lần
    const mic = $('#mic');
    if (!mic) return;
    // giữ để nói: không vẽ lại màn khi đang giữ (trên điện thoại, xóa nút đang chạm sẽ làm mất sự kiện thả tay)
    const stop = () => {
      window.removeEventListener('pointerup', stop); window.removeEventListener('pointercancel', stop);
      App.st.held = false;
      if (App.st.recording) stopRec();
    };
    mic.addEventListener('pointerdown', (ev) => {
      ev.preventDefault();
      try { mic.setPointerCapture(ev.pointerId); } catch (e) { /* bỏ qua */ }
      App.st.held = true;
      // mở bộ xử lý âm thanh ngay trong lúc chạm (iPhone chỉ cho mở khi người dùng vừa bấm) để sóng nhảy theo giọng thật
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC && !App.audioCtx) { try { App.audioCtx = new AC(); } catch (e) { /* bỏ qua */ } }
      if (App.audioCtx && App.audioCtx.state === 'suspended') App.audioCtx.resume().catch(() => {});
      window.addEventListener('pointerup', stop); window.addEventListener('pointercancel', stop);
      if (!App.st.recording) startRec();
    });
    mic.addEventListener('contextmenu', (e) => e.preventDefault());
  },
  act: {
    // Chốt sổ bấm được trong mọi trường hợp: AI còn chỗ chưa chắc thì món chưa rõ chia đều cho cả nhóm,
    // chưa chia được lần nào thì chia đều luôn rồi sang bước chốt
    chot: async () => {
      if (!App.data.result) {
        busy(true, 'Mình đang tính tiền', '', 'dangnghe');
        try { App.data = await post(`/api/bills/${App.data.id}/split`, { utterance: 'chia đều' }); } finally { busy(false); }
      }
      go(`#/keo/${App.data.id}/chot`);
    },
    editItem: (el) => shareSheet(App.data, +el.dataset.i),
    type: () => sheet(`<h2>Gõ cách chia</h2>
      <textarea class="input" id="ut" placeholder="Ví dụ: Lẩu với bò chia đều 5 người. Nam không ăn tôm. Huy bao nước.">${esc(App.data.utterance && App.data.utterance !== 'chia đều' ? App.data.utterance : '')}</textarea>
      <button class="btn yellow" data-act="send">Chia theo câu này</button>`, {
      send: async () => {
        const u = $('#ut').value.trim() || 'chia đều';
        closeSheet(); busy(true, 'Mình đang hiểu cách chia', '', 'dangnghe', ['Hiểu ai ăn món nào', 'Tính tiền từng người']);
        try { App.data = await post(`/api/bills/${App.data.id}/split`, { utterance: u }); App.st.fresh = true; draw(); } finally { busy(false); }
      },
    }),
  },
};
async function startRec() {
  if (!navigator.mediaDevices || !window.MediaRecorder) return toast('Trình duyệt chưa ghi âm được, bấm "Gõ chữ" nhé', true);
  let stream;
  const asking = setTimeout(async () => { // máy đang hiện hộp hỏi quyền: nhắc bấm Cho phép
    if (micLive()) return;
    try { if ((await navigator.permissions.query({ name: 'microphone' })).state !== 'prompt') return; } catch (e) { /* không hỏi được trạng thái: cứ nhắc */ }
    if (!micLive()) toast('Bấm "Cho phép" để AI bao? dùng micro nha');
  }, 500);
  try { stream = await micGet(); } catch (e) { App.st.held = false; return micError(e); } finally { clearTimeout(asking); }
  if (App.st.recording) return; // bấm hai lần liền trong lúc chờ quyền
  if (!App.st.held || !$('#mic')) { // thả tay trong lúc máy hỏi quyền: micro vẫn mở sẵn, lần giữ sau ghi được ngay
    toast('Micro sẵn sàng rồi. Giữ nút đỏ trong lúc nói nha');
    micKeep();
    return;
  }
  clearTimeout(micIdle);
  const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg'].find((t) => MediaRecorder.isTypeSupported(t)) || '';
  const chunks = [];
  const r = rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  r.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  r.onstop = async () => { // không tắt micro ở đây: lần giữ sau dùng lại, rời màn nói mới trả
    const blob = new Blob(chunks, { type: r.mimeType || type || 'audio/webm' });
    const ext = (blob.type.includes('mp4') ? 'mp4' : blob.type.includes('ogg') ? 'ogg' : 'webm');
    if (rec === r) rec = null;
    micKeep();
    if (blob.size < 2000) { toast('Giữ lâu hơn một chút rồi nói nha', true); return; }
    const fd = new FormData(); fd.append('audio', blob, `rec.${ext}`);
    busy(true, 'Mình đang nghe', '', 'dangnghe', ['Chép lại lời bạn nói', 'Hiểu ai ăn món nào', 'Tính tiền từng người']);
    try { App.data = await api(`/api/bills/${App.data.id}/voice`, { method: 'POST', body: fd }); App.st.fresh = true; draw(); }
    catch (e) { toast(e.message, true); } finally { busy(false); }
  };
  r.start();
  haptic(12);
  App.st.recording = true; App.st.sec = 0; recUI(true);
  liveWave(stream);
  App.st.tick = setInterval(() => { App.st.sec++; recUI(true); if (App.st.sec >= 30) stopRec(); }, 1000);
}
// sóng âm nhảy theo giọng thật (AnalyserNode). Không hỗ trợ thì giữ sóng chạy sẵn bằng CSS.
function liveWave(stream) {
  const ctx = App.audioCtx;
  const box = $('#vbox'), bars = [...document.querySelectorAll('#vbox .wave i')];
  if (!ctx || !box || !bars.length || reduced()) return;
  try {
    const src = ctx.createMediaStreamSource(stream), an = ctx.createAnalyser();
    an.fftSize = 128; an.smoothingTimeConstant = 0.55; src.connect(an);
    const buf = new Uint8Array(an.frequencyBinCount);
    box.classList.add('live');
    const tick = () => {
      if (!App.st.recording || !box.isConnected) {
        box.classList.remove('live'); bars.forEach((b) => { b.style.transform = ''; });
        try { src.disconnect(); } catch (e) { /* bỏ qua */ }
        return;
      }
      an.getByteFrequencyData(buf);
      bars.forEach((b, i) => {
        const k = Math.abs(i - (bars.length - 1) / 2) / (bars.length / 2); // giữa ứng với giọng trầm (mạnh), hai đầu giọng cao
        const v = buf[1 + Math.floor(k * 14) + (i % 2)] / 255;
        b.style.transform = `scaleY(${(0.3 + v * 1.25).toFixed(2)})`;
      });
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  } catch (e) { box.classList.remove('live'); }
}
function stopRec() {
  clearInterval(App.st.tick);
  if (App.st.recording) haptic(8);
  App.st.recording = false;
  if (rec && rec.state !== 'inactive') rec.stop();
  recUI(false);
}
function recUI(on) {
  const box = $('#vbox'), mic = $('#mic'), head = $('#vhead'), tm = $('#vtime'), lbl = $('#miclbl');
  if (box) box.classList.toggle('rec', on);
  if (mic) mic.classList.toggle('rec', on);
  if (head) head.textContent = on ? 'Đang nghe...' : head.dataset.idle;
  if (tm) tm.textContent = on ? '0:' + String(App.st.sec || 0).padStart(2, '0') : '';
  if (lbl) lbl.textContent = on ? 'Thả để gửi' : 'Giữ để nói';
}

// ---------- 4. chốt số tiền ----------
S.confirm = {
  load: async (p) => {
    const [bill, payees] = await Promise.all([api(`/api/bills/${p.id}`), api('/api/payees')]);
    if (bill.status === 'requested') { setTimeout(() => go(`#/keo/${p.id}/theo-doi`)); throw new Error('Kèo đã gửi link rồi'); }
    if (!bill.result) { setTimeout(() => go(`#/keo/${p.id}/cach-chia`)); throw new Error('Cần chia xong trước khi chốt'); }
    return { bill, payees };
  },
  view: ({ bill, payees }) => {
    const r = bill.result, others = bill.members.filter((m) => m !== bill.payer);
    const multi = ((bill.receipt && bill.receipt.parts) || []).length > 1 || (bill.bills || []).length > 1;
    const ex = extrasOf(bill.receipt);
    const pv = bill.payee_view;
    return `<div class="screen with-bar" style="background:var(--mint)">
      ${topBar('Chốt số tiền', `#/keo/${bill.id}/cach-chia`, 'Bước 3/3').replace('class="top"', 'class="top" style="background:var(--mint)"')}
      <div class="pad" style="position:relative;margin-top:10px">
        ${mascot('100', 'position:absolute;right:14px;top:-26px;width:88px;transform:rotate(8deg);z-index:2', { cls: 'stamp' })}
        <div class="receipt">
          <button class="linkbtn" data-act="rename" style="display:flex;color:var(--muted);font-size:12px;font-weight:800;letter-spacing:.06em;padding-right:90px;text-align:left" aria-label="Đổi tên kèo">KÈO ${esc((bill.title || 'chưa đặt tên').toUpperCase())} · ${dm(bill.created)} ✎</button>
          <div class="money" style="font-size:40px;margin-top:2px"><span data-count="${r.total}" data-delay="350" data-dur="900">${money(r.total)}</span></div>
          <div class="small muted" style="margin-bottom:8px;max-width:240px">${(+bill.receipt.discount ? 'Đã trừ giảm giá' + (+bill.receipt.vat || +bill.receipt.service_fee ? ', gồm phí và VAT' : '') + ', chia theo phần ăn' : ex ? 'Đã gồm phí phục vụ và VAT, chia theo phần ăn' : 'Chia theo phần ăn của từng người')}</div>
          ${bill.members.map((m, i) => {
            const open = (App.st.open || []).includes(m);
            return `<div class="pitem ${open ? 'open' : ''}">
              <button class="prow" style="--i:${i}" data-act="detail" data-m="${esc(m)}" aria-expanded="${open}" aria-controls="pd${i}">${av(m, 'sm')}
                <b class="grow" style="font-size:14px;min-width:0;overflow-wrap:anywhere">${esc(m)}${m === bill.payer ? ' (bạn)' : ''}</b>
                <span class="money" style="font-size:19px">${money(r.per_person[m])}</span><span class="pchev" aria-hidden="true">${ico('down', 16, 2.8)}</span></button>
              <div class="pdet" id="pd${i}" role="region" aria-label="Chi tiết của ${esc(m)}"><div><div class="pdet-in">${personDetail(r.details && r.details[m], m === bill.payer, multi)}</div></div></div>
            </div>`;
          }).join('')}
        </div>
        ${zigzag()}
        <div class="card flat row" style="margin-top:16px;padding:10px 12px">
          <span class="tile" style="width:38px;height:38px;background:var(--yellow)">${ico('wallet', 20, 2.3)}</span>
          <span class="grow col">${pv ? `<span class="small muted">Tiền về tài khoản của bạn</span><b style="font-size:14px">${esc(pv.bank_name)} · ${esc(pv.account_masked)}</b>` : `<b style="font-size:14px;color:var(--red-t)">Chưa có tài khoản nhận tiền</b><span class="small muted">Thêm một tài khoản để bạn bè chuyển vào</span>`}</span>
          <button class="btn xs" data-act="payee">${pv ? 'Đổi' : 'Thêm'}</button>
        </div>
        ${bill.status === 'needs_clarification' && (bill.questions || []).length ? `<div style="margin-top:12px">${bubble(`<b>AI còn chưa chắc:</b><br>${bill.questions.map(esc).join('<br>')}<br>Món chưa rõ đang chia đều cho cả nhóm. Muốn sửa thì quay lại bước nói cách chia.`, 'warn')}</div>` : ''}
        ${r.warnings && r.warnings.length ? `<div style="margin-top:12px">${bubble(r.warnings.map(esc).join('<br>'), 'warn')}</div>` : ''}
      </div>
      <div class="actbar" style="background:var(--mint)"><button class="btn blue full shine" data-act="send" ${pv && others.length ? '' : 'disabled'}>${ico('share', 20, 2.5)}Gửi link cho ${others.length} người</button></div>
    </div>`;
  },
  act: {
    // mở/đóng phần chi tiết của một người (không vẽ lại cả màn để hộp trượt mở mượt)
    detail: (el) => {
      const box = el.closest('.pitem'), on = !box.classList.contains('open');
      box.classList.toggle('open', on); el.setAttribute('aria-expanded', String(on));
      App.st.open = [...(App.st.open || []).filter((m) => m !== el.dataset.m), ...(on ? [el.dataset.m] : [])];
      haptic(6);
      if (on) setTimeout(() => { if (box.isConnected) box.scrollIntoView({ block: 'nearest', behavior: reduced() ? 'auto' : 'smooth' }); }, 320);
    },
    rename: () => sheet(`<h2>Tên kèo</h2><input class="input" id="tt" value="${esc(App.data.bill.title || '')}" placeholder="vd: Lẩu Thái"><button class="btn yellow" data-act="ok">Lưu</button>`, {
      ok: async () => { App.data.bill = await api(`/api/bills/${App.data.bill.id}`, { method: 'PATCH', json: { title: $('#tt').value } }); closeSheet(); draw(); },
    }),
    payee: () => payeeSheet(App.data.payees, async (body) => {
      App.data.bill = await put(`/api/bills/${App.data.bill.id}/payee`, body);
      App.data.payees = await api('/api/payees'); draw();
    }),
    send: async () => {
      busy(true, 'Đang gửi link cho mọi người', '', 'do');
      try { await post(`/api/bills/${App.data.bill.id}/request`); App.draft = null; go(`#/keo/${App.data.bill.id}/theo-doi?moi=1`); } finally { busy(false); }
    },
  },
};

// bảng chọn hoặc thêm tài khoản nhận tiền (dùng ở Chốt số tiền và tab Tôi)
async function payeeSheet(list, onPick) {
  const banks = await api('/api/banks');
  sheet(`<h2>Tài khoản nhận tiền</h2>
    ${list.map((p) => `<button class="card flat row" style="width:100%;text-align:left" data-act="pick" data-id="${p.id}">
      <span class="tile" style="width:38px;height:38px;background:var(--lblue)">${ico('wallet', 20, 2.3)}</span>
      <span class="grow col"><b style="font-size:14px">${esc(p.bank_name)} · ${esc(p.account_masked)}</b><span class="small muted">${esc(p.label)}${p.is_default ? ' · Mặc định' : ''}</span></span></button>`).join('')}
    <div class="card flat stack" style="gap:10px">
      <b>Thêm tài khoản mới</b>
      <label class="btn sm" style="border-style:dashed;box-shadow:none">${ico('qr', 18, 2.3)}Chụp mã QR nhận tiền<input type="file" accept="image/*" class="sr" data-change="qr"></label>
      <div class="small muted center">hoặc nhập tay</div>
      <select class="input" id="pb" aria-label="Ngân hàng">${banks.map((b) => `<option value="${b.code}">${esc(b.name)}</option>`).join('')}</select>
      <input class="input" id="pn" inputmode="numeric" placeholder="Số tài khoản" aria-label="Số tài khoản">
      <input class="input" id="pa" placeholder="Tên chủ tài khoản (không bắt buộc)" aria-label="Tên chủ tài khoản">
      <button class="btn yellow" data-act="addManual">Lưu và dùng tài khoản này</button>
    </div>`, {
    pick: async (el) => { closeSheet(); await onPick({ payee_id: el.dataset.id }); toast('Đã đổi tài khoản nhận tiền'); },
    qr: async (el) => {
      const f = el.files[0]; if (!f) return;
      const fd = new FormData(); fd.append('label', 'Tài khoản từ mã QR'); fd.append('image', f, f.name || 'qr.jpg');
      const p = await api('/api/payees', { method: 'POST', body: fd });
      closeSheet(); await onPick({ payee_id: p.id }); toast(`Đã thêm ${p.bank_name} ${p.account_masked}`);
    },
    addManual: async () => {
      const fd = new FormData();
      const b = banks.find((x) => x.code === $('#pb').value);
      fd.append('label', `${b ? b.name : 'Ngân hàng'} của tôi`); fd.append('bank', $('#pb').value);
      fd.append('account_no', $('#pn').value.replace(/\s/g, '')); fd.append('account_name', $('#pa').value);
      const p = await api('/api/payees', { method: 'POST', body: fd });
      closeSheet(); await onPick({ payee_id: p.id }); toast(`Đã thêm ${p.bank_name} ${p.account_masked}`);
    },
  });
}
