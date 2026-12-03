"""Tạo tài khoản demo: ba người đã là bạn bè và có sẵn một nhóm. Chạy: python -m app.seed
Mật khẩu demo ghi công khai trong tài liệu nộp, chỉ dùng cho bản thi (đặt DEMO_PASSWORD để đổi)."""
import os
from contextlib import closing

from . import accounts, store

DEMO = [("nhan", "Nhân"), ("nam", "Nam"), ("khanh", "Khánh")]


def seed() -> None:
    password = os.getenv("DEMO_PASSWORD", "demo123")
    with closing(store._conn()) as c:
        have = {r[0] for r in c.execute("SELECT username FROM users").fetchall()}
    for u, d in DEMO:
        if u not in have:
            accounts.register(u, d, password)
    for u, _ in DEMO[1:]:
        accounts.request_friend("nhan", u)
    accounts.request_friend("nam", "khanh")
    for u, _ in DEMO[1:]:
        try:
            accounts.accept_friend(u, "nhan")
        except accounts.AccountError:
            pass
    try:
        accounts.accept_friend("khanh", "nam")
    except accounts.AccountError:
        pass
    if not accounts.list_groups("nhan"):
        accounts.create_group("nhan", "Nhóm đi ăn", ["nam", "khanh"])




# ---------- dữ liệu kèo mẫu khớp đặc tả UI (mục 6), cho tài khoản nam ----------

STORY_PEOPLE = [  # tên đăng nhập, tên hiển thị, số điện thoại (số giả)
    ("nam", "Nam", "0909123168"), ("minh", "Minh", "0912000001"), ("lan", "Lan", "0912000002"),
    ("huy", "Huy", "0912000003"), ("thao", "Thảo", "0912000004"), ("vyvy", "Vy", "0912000005"),
    ("khoa", "Khoa", "0912000006"), ("phuc", "Phúc", "0912000007"), ("dat", "Đạt", "0912000008"),
    ("tuananh", "Tuấn Anh", "0912000468"),
]
STORY_MARKER = "demo-lau-thai-2911"

# Tài khoản nhận tiền mặc định của `nam`: tài khoản Vietcombank thật của tác giả, để giám khảo quét thử mã QR
# thấy đúng người nhận thay vì một số bịa. Mã QR gốc dựng từ BIN + số tài khoản trùng từng ký tự với mã QR
# nhận tiền do app Vietcombank tạo (tests/test_qr.py). Tài khoản của các bạn khác trong dữ liệu mẫu vẫn là số giả.
NAM_BANK = ("970436", "1025971419", "NGUYEN TRUNG NAM", "Vietcombank của Nam")
_OLD_NAM_ACCOUNTS = {("970436", "0123456789"), ("970422", "0987657702")}  # số bịa của Nam trong dữ liệu mẫu cũ


def nam_payee() -> dict:
    from . import qrparse

    bin_, no, name, label = NAM_BANK
    return {"bank_id": bin_, "account_no": no, "account_name": name, "payload": qrparse.build_payload(bin_, no), "label": label}


def _bill_dict(bid, created, owner, title, group, people, bills, plan, utterance):
    """Dựng một kèo đã chia xong (chưa gửi link). `people`: [(tên đăng nhập, tên hiển thị)], người trả quán là `owner`."""
    from src.calc import compute_split
    from src.pipeline import merge_receipts
    from src.schemas import Receipt, SplitPlan

    receipts = [Receipt(**b["receipt"]) for b in bills]
    merged = merge_receipts(receipts)
    labels = [d for _, d in people]
    payer = dict(people)[owner]
    result = compute_split(merged, SplitPlan(**plan), labels, payer=payer)
    return {
        "id": bid, "created": created, "status": "ready", "owner": owner, "title": title,
        "group": group, "members": labels, "people": {d: u for u, d in people}, "guests": {}, "payer": payer,
        "payee": None, "bills": bills, "receipt": merged.model_dump(), "utterance": utterance,
        "plan": SplitPlan(**plan).model_dump(), "result": result.model_dump(), "questions": [], "requests": [],
    }


def _send(bill, payee, sent_at, states):
    """Tạo link cho từng người (trừ người trả quán) với trạng thái cho sẵn.
    `states`: {tên hiển thị: dict(opened=phút, agreed=phút, paid=phút, reminders=[(phút, kiểu, lời)])} tính từ lúc gửi."""
    from datetime import datetime, timedelta

    from . import payees

    fmt = "%Y-%m-%d %H:%M:%S"
    t0 = datetime.strptime(sent_at, fmt)
    at = lambda m: (t0 + timedelta(minutes=m)).strftime(fmt) if m is not None else None  # noqa: E731
    bill["payee"] = payee
    taken: set[str] = set()
    reqs = []
    for member, amount in bill["result"]["per_person"].items():
        if member == bill["payer"] or amount <= 0:
            continue
        st = states.get(member, {})
        code = store.new_code(taken)
        taken.add(code)
        token = store.new_token()
        paid = st.get("paid")
        reqs.append({
            "member": member, "username": bill["people"][member], "amount": amount, "token": token, "code": code,
            "payload": payees.request_payload(payee, amount, code),
            "qr_url": f"/api/pay/{token}/qr.png",
            "status": "received" if paid is not None else ("claimed_paid" if st.get("claimed") else "pending"),
            "paid_amount": amount if paid is not None else 0, "manual_amount": 0, "txs": [],
            "sent_at": sent_at, "opened_at": at(st.get("opened", paid)), "agreed_at": at(st.get("agreed", paid)),
            "reminders": [{"at": at(m), "tone": tone, "text": text} for m, tone, text in st.get("reminders", [])],
            **({"paid_at": at(paid)} if paid is not None else {}),
        })
    bill["requests"] = reqs
    bill["status"] = "requested"
    return bill


def _receipt(items, fee_rate=0.0, vat_rate=0.0, store_name=None):
    """items: [(tên, số lượng, thành tiền, độ tin cậy)]. Phí phục vụ tính trước, VAT tính trên (tạm tính + phí)."""
    sub = sum(t for _, _, t, _ in items)
    fee = round(sub * fee_rate)
    vat = round((sub + fee) * vat_rate)
    return {
        "items": [{"name": n, "qty": q, "total": t, "confidence": c} for n, q, t, c in items],
        "vat": vat, "service_fee": fee, "discount": 0, "total": sub + fee + vat, "store": store_name,
    }


def seed_story() -> None:
    """Tạo bạn bè, nhóm, tài khoản nhận tiền và các kèo tháng 11 đúng như mockup và đặc tả.
    Chạy nhiều lần không tạo trùng. Mật khẩu mọi tài khoản: DEMO_PASSWORD (mặc định demo123)."""
    from . import payees  # noqa: F401  (đảm bảo bảng payees đã có)

    password = os.getenv("DEMO_PASSWORD", "demo123")
    if store.load(STORY_MARKER):
        return
    with closing(store._conn()) as c:
        have = {r[0] for r in c.execute("SELECT username FROM users").fetchall()}
    for u, d, phone in STORY_PEOPLE:
        if u not in have:
            accounts.register(u, d, password, phone)
        else:
            try:
                accounts.update_profile(u, phone=phone)
            except accounts.AccountError:
                pass
    for u, _, _ in STORY_PEOPLE[1:-1]:  # Nam là bạn của mọi người trừ Tuấn Anh (đang chờ đồng ý)
        accounts.request_friend("nam", u)
        try:
            accounts.accept_friend(u, "nam")
        except accounts.AccountError:
            pass
    for a, b in [("lan", "vyvy"), ("lan", "thao"), ("minh", "lan"), ("minh", "huy"), ("minh", "thao"), ("lan", "huy"),
                 ("huy", "thao"), ("khoa", "vyvy"), ("khoa", "phuc"), ("vyvy", "phuc"), ("vyvy", "thao")]:
        accounts.request_friend(a, b)
        try:
            accounts.accept_friend(b, a)
        except accounts.AccountError:
            pass
    accounts.request_friend("tuananh", "nam")  # lời mời kết bạn đang chờ ở tab Nhóm

    g_lau = accounts.create_group("nam", "Hội Lẩu Bách Khoa", ["minh", "lan", "huy", "thao"], icon="chaytui")
    g_doan = accounts.create_group("nam", "Nhóm đồ án", ["khoa", "vyvy", "phuc", "dat"], icon="100")
    g_ts = accounts.create_group("nam", "Hội trà sữa thứ 6", ["lan", "vyvy", "thao"], icon="tang2")

    def payee(owner, bin_, no, name, label, payload=""):
        with store._lock, closing(store._conn()) as c:
            c.execute("INSERT OR IGNORE INTO payees VALUES (?,?,?,?,?,?,?,?)",
                      (store.new_id(), owner, label, bin_, no, name, payload, 1))
            c.commit()
        return {"bank_id": bin_, "account_no": no, "account_name": name, "payload": payload, "label": label}

    p_nam = payee("nam", *NAM_BANK, payload=nam_payee()["payload"])
    p_lan = payee("lan", "970422", "0912000002", "TRAN THI LAN", "MB của Lan")
    p_minh = payee("minh", "970407", "1903000001", "LE VAN MINH", "Techcombank của Minh")
    p_huy = payee("huy", "970436", "0111000003", "PHAM GIA HUY", "Vietcombank của Huy")

    lau5 = [("nam", "Nam"), ("minh", "Minh"), ("lan", "Lan"), ("huy", "Huy"), ("thao", "Thảo")]
    G = lambda g: {"id": g["id"], "name": g["name"]}  # noqa: E731
    fast = lambda m: {"paid": m}  # noqa: E731
    saved = []

    # 1. Kèo Lẩu Thái 29/11 (Nam trả quán): đúng số liệu đặc tả mục 6
    b = _bill_dict(
        STORY_MARKER, "2026-11-29 19:40:00", "nam", "Lẩu Thái", G(g_lau), lau5,
        [
            {"name": "Đồ ăn", "images": [], "receipt": _receipt([
                ("Lẩu Thái (lớn)", 1, 289000, 0.95), ("Ba chỉ bò Mỹ", 2, 258000, 0.62),
                ("Tôm sú", 1, 159000, 0.93), ("Pizza hải sản", 1, 179000, 0.9)], 0.05, 0.08, "Lẩu Thái Bách Khoa")},
            {"name": "Nước uống", "images": [], "receipt": _receipt([
                ("Trà đào", 5, 175000, 0.96), ("Coca-Cola", 2, 40000, 0.97)], 0.05, 0.08)},
        ],
        {"assignments": [{"index": 2, "participants": ["Minh", "Lan", "Huy", "Thảo"]},
                         {"index": 3, "participants": ["Lan", "Minh"]},
                         {"index": 4, "participants": ["Huy"]}, {"index": 5, "participants": ["Huy"]}]},
        "Lẩu với bò chia đều 5 người. Nam không ăn tôm. Pizza của Lan với Minh. Huy bao nước.",
    )
    saved.append(_send(b, p_nam, "2026-11-29 20:00:00", {
        "Minh": fast(5), "Thảo": fast(120), "Lan": {"opened": 30, "agreed": 31}, "Huy": {},
    }))

    # 2. Karaoke 27/11 (Nam trả quán, nhóm đồ án): Vy còn nợ 150.000
    b = _bill_dict(
        "demo-karaoke-2711", "2026-11-27 21:00:00", "nam", "Karaoke", G(g_doan),
        [("nam", "Nam"), ("khoa", "Khoa"), ("vyvy", "Vy"), ("phuc", "Phúc")],
        [{"name": "Bill 1", "images": [], "receipt": _receipt([("Phòng hát 3 giờ", 1, 450000, 0.95),
                                                                ("Trái cây và nước", 1, 150000, 0.9)])}],
        {"assignments": []}, "chia đều",
    )
    saved.append(_send(b, p_nam, "2026-11-27 23:30:00", {"Khoa": fast(40), "Phúc": fast(300), "Vy": {"opened": 60}}))

    # 3. Cà phê học nhóm 28/11 (Nam trả quán): xong rồi
    b = _bill_dict(
        "demo-cafe-2811", "2026-11-28 10:00:00", "nam", "Cà phê học nhóm", G(g_doan),
        [("nam", "Nam"), ("khoa", "Khoa"), ("vyvy", "Vy"), ("phuc", "Phúc"), ("dat", "Đạt")],
        [{"name": "Bill 1", "images": [], "receipt": _receipt([("Cà phê sữa đá", 3, 105000, 0.95),
                                                                ("Bạc xỉu", 2, 70000, 0.95), ("Bánh mì que", 4, 40000, 0.9)])}],
        {"assignments": []}, "chia đều",
    )
    saved.append(_send(b, p_nam, "2026-11-28 10:30:00", {"Khoa": fast(10), "Vy": fast(25), "Phúc": fast(60), "Đạt": fast(90)}))

    # 4. Nam đang nợ: Trà sữa thứ 6 (Lan trả quán) 51.000 và Bánh tráng trộn (Minh trả quán) 35.000
    b = _bill_dict(
        "demo-trasua-2811", "2026-11-28 19:00:00", "lan", "Trà sữa thứ 6", G(g_ts),
        [("lan", "Lan"), ("nam", "Nam"), ("vyvy", "Vy"), ("thao", "Thảo")],
        [{"name": "Bill 1", "images": [], "receipt": _receipt([("Trà sữa trân châu", 4, 156000, 0.95),
                                                                ("Bánh flan", 4, 48000, 0.92)])}],
        {"assignments": []}, "chia đều",
    )
    saved.append(_send(b, p_lan, "2026-11-28 19:30:00", {
        "Vy": fast(15), "Thảo": fast(40),
        "Nam": {"opened": 5, "reminders": [(1440, "khéo", "Nam ơi, nhắc nhẹ nhé: phần 51.000đ trà sữa thứ 6 gửi Lan giúp mình với!")]},
    }))
    b = _bill_dict(
        "demo-banhtrang-2611", "2026-11-26 16:00:00", "minh", "Bánh tráng trộn", G(g_lau),
        [("minh", "Minh"), ("nam", "Nam"), ("lan", "Lan"), ("huy", "Huy"), ("thao", "Thảo")],
        [{"name": "Bill 1", "images": [], "receipt": _receipt([("Bánh tráng trộn", 5, 125000, 0.94),
                                                                ("Trà tắc", 5, 50000, 0.95)])}],
        {"assignments": []}, "chia đều",
    )
    saved.append(_send(b, p_minh, "2026-11-26 16:20:00", {"Lan": fast(30), "Huy": fast(4320), "Thảo": fast(90), "Nam": {"opened": 10}}))

    # 5. Các kèo cũ của Hội Lẩu Bách Khoa (tổng kết tháng: 7 kèo, 4.862.000đ; Lan ứng trước 4/7; Huy trả muộn nhất)
    old = [
        ("demo-nuong-2211", "2026-11-22 20:00:00", "lan", "Nướng Hàn Quốc", p_lan,
         [("Ba chỉ heo nướng", 3, 420000, 0.95), ("Sườn bò", 2, 380000, 0.93), ("Soju", 4, 180000, 0.96)], 5300),
        ("demo-launam-1811", "2026-11-18 19:30:00", "lan", "Lẩu nấm", p_lan,
         [("Lẩu Thái", 1, 289000, 0.95), ("Nấm thập cẩm", 2, 180000, 0.92), ("Rau và mì", 1, 131000, 0.9)], 4800),
        ("demo-trasua-1511", "2026-11-15 15:00:00", "lan", "Trà sữa + bánh tráng", p_lan,
         [("Trà sữa", 4, 180000, 0.95), ("Bánh tráng nướng", 4, 140000, 0.9)], 5300),
        ("demo-lau-1111", "2026-11-11 19:00:00", "huy", "Lẩu Thái", p_huy,
         [("Lẩu Thái", 1, 289000, 0.95), ("Đậu hũ, rau", 1, 70600, 0.9)], None),
        ("demo-lau-0811", "2026-11-08 19:00:00", "lan", "Lẩu Thái", p_lan,
         [("Lẩu Thái", 1, 289000, 0.96), ("Bò Mỹ", 3, 387000, 0.93), ("Hải sản", 1, 320000, 0.9),
          ("Nước ngọt", 6, 184000, 0.95)], 5740),
    ]
    for bid, created, owner, title, pay, items, huy_late in old:
        ppl = [(owner, dict(lau5)[owner])] + [x for x in lau5 if x[0] != owner]
        if title == "Trà sữa + bánh tráng":
            ppl = [x for x in ppl if x[0] != "minh"]
        b = _bill_dict(bid, created, owner, title, G(g_lau), ppl,
                       [{"name": "Bill 1", "images": [], "receipt": _receipt([(n, q, t, c) for n, q, t, c in items])}],
                       {"assignments": []}, "chia đều")
        sent = created[:11] + "22:00:00"
        states = {d: fast(20 + 13 * i) for i, (_, d) in enumerate(ppl[1:])}
        if "Huy" in states and huy_late:
            states["Huy"] = fast(huy_late)
        saved.append(_send(b, pay, sent, states))

    for b in saved:
        store.save(b)
    _seed_notes(saved)


def _seed_notes(saved: list[dict]) -> None:
    """Hộp thông báo của Nam có sẵn vài tin (đúng giờ của các kèo mẫu) để chấm đỏ trên trang chủ có nội dung."""
    import json

    by_id = {b["id"]: b for b in saved}
    money = lambda n: f"{n:,}".replace(",", ".") + "đ"  # noqa: E731
    lau, ts, bt = by_id[STORY_MARKER], by_id["demo-trasua-2811"], by_id["demo-banhtrang-2611"]
    req = lambda b, m: next(r for r in b["requests"] if r["member"] == m)  # noqa: E731
    notes = [  # (giờ, loại, tiêu đề, nội dung, dữ liệu, đã đọc)
        ("2026-11-26 16:20:00", "request", f"Minh rủ bạn trả {money(req(bt, 'Nam')['amount'])}", "Kèo Bánh tráng trộn · Hội Lẩu Bách Khoa",
         {"bill_id": bt["id"], "token": req(bt, "Nam")["token"]}, 1),
        ("2026-11-28 19:30:00", "request", f"Lan rủ bạn trả {money(req(ts, 'Nam')['amount'])}", "Kèo Trà sữa thứ 6 · Hội trà sữa thứ 6",
         {"bill_id": ts["id"], "token": req(ts, "Nam")["token"]}, 1),
        ("2026-11-29 19:30:00", "reminder", f"Lan nhắc bạn trả {money(req(ts, 'Nam')['amount'])}", req(ts, "Nam")["reminders"][0]["text"],
         {"bill_id": ts["id"], "token": req(ts, "Nam")["token"]}, 0),
        ("2026-11-29 20:05:00", "received", f"Minh đã trả {money(req(lau, 'Minh')['amount'])}", "Kèo Lẩu Thái · tiền về khớp mã",
         {"bill_id": lau["id"], "member": "Minh"}, 1),
        ("2026-11-29 20:31:00", "agreed", f"Lan đã đồng ý phần {money(req(lau, 'Lan')['amount'])}", "Kèo Lẩu Thái",
         {"bill_id": lau["id"], "member": "Lan"}, 0),
        ("2026-11-29 22:00:00", "received", f"Thảo đã trả {money(req(lau, 'Thảo')['amount'])}", "Kèo Lẩu Thái · tiền về khớp mã",
         {"bill_id": lau["id"], "member": "Thảo"}, 0),
    ]
    with store._lock, closing(store._conn()) as c:
        for created, kind, title, body, data, read in notes:
            c.execute(
                "INSERT INTO notifications (id, username, kind, title, body, data, created, read) VALUES (?,?,?,?,?,?,?,?)",
                (store.new_id(), "nam", kind, title, body, json.dumps(data, ensure_ascii=False), created, read),
            )
        c.commit()


def use_real_nam_account() -> int:
    """Cơ sở dữ liệu tạo từ bản cũ (vd. ổ đĩa trên Render) còn số tài khoản bịa của Nam: đổi sang tài khoản thật,
    cả tài khoản nhận tiền đã lưu lẫn các kèo của Nam (người nhận và mã QR từng khoản, giữ nguyên số tiền và mã nội dung).
    Chạy lúc khởi động, chạy lại không đổi gì. Trả về số kèo đã sửa."""
    from . import payees

    real = nam_payee()
    key = (real["bank_id"], real["account_no"])
    with store._lock, closing(store._conn()) as c:
        rows = c.execute("SELECT id, bin, account_no FROM payees WHERE owner='nam'").fetchall()
        fake = [r for r in rows if (r[1], r[2]) in _OLD_NAM_ACCOUNTS]
        if fake:
            c.executemany("DELETE FROM payees WHERE id=?", [(r[0],) for r in fake])
            if not any((r[1], r[2]) == key for r in rows):
                c.execute("INSERT INTO payees VALUES (?,?,?,?,?,?,?,?)",
                          (store.new_id(), "nam", real["label"], *key, real["account_name"], real["payload"], 1))
            c.execute("UPDATE payees SET is_default = (bin=? AND account_no=?) WHERE owner='nam'", key)
            c.commit()
    fixed = 0
    for bill in store.all_bills():
        p = bill.get("payee") or {}
        if bill.get("owner") != "nam" or (p.get("bank_id"), p.get("account_no")) not in _OLD_NAM_ACCOUNTS:
            continue
        bill["payee"] = dict(real)
        for r in bill.get("requests") or []:
            r["payload"] = payees.request_payload(real, r["amount"], r["code"])
        store.save(bill)
        fixed += 1
    return fixed


if __name__ == "__main__":
    seed()
    seed_story()
    use_real_nam_account()
    print("Đã tạo tài khoản demo: nhan, nam, khanh và dữ liệu kèo mẫu (đăng nhập: nam / demo123)")
