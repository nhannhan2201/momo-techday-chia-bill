"""Chạy web app với AI GIẢ LẬP: không cần key, không gọi mạng.

Dùng để thử giao diện, chụp màn hình, quay video dự phòng khi mạng yếu. KHÔNG dùng để chấm thi hay deploy:
bản thật chạy bằng `uvicorn app.main:app` với `.env` đầy đủ.

    python run_mock_ai.py            # mở http://localhost:8000, đăng nhập nam / demo123
    MOCK_DELAY=4 python run_mock_ai.py   # giả lập AI chậm 4 giây như thật (để xem màn chờ, quay video)

AI giả lập làm gì:
- Đọc bill: ảnh đầu tiên của kèo ra bill đồ ăn kèo Lẩu Thái, các bill sau ra bill nước (đúng số liệu đặc tả mục 6).
- Nghe giọng nói: luôn nghe ra câu mẫu "Lẩu với bò chia đều. Nam không ăn tôm. Pizza của Lan với Minh. Huy bao nước."
- Hiểu câu chia: luật đơn giản cho các mẫu "X không ăn Y", "X bao Y", "Y của A với B"; còn lại chia đều.
- Viết lời nhắc: câu mẫu theo kiểu khéo hoặc lầy.
"""
import os
import re
import threading
import time

os.environ.setdefault("SEED_DEMO", "1")
os.environ.setdefault("DEMO_MODE", "1")
os.environ.setdefault("BILLS_DB", "store/mock.db")
os.environ.setdefault("AUTO_REMIND", "0")

from src import llm  # noqa: E402
from src.calc import norm  # noqa: E402
from src.schemas import Assignment, Receipt, SplitPlan  # noqa: E402

FOOD = [("Lẩu Thái (lớn)", 1, 289000, 0.95), ("Ba chỉ bò Mỹ", 2, 258000, 0.62), ("Tôm sú", 1, 159000, 0.93),
        ("Pizza hải sản", 1, 179000, 0.9)]
DRINKS = [("Trà đào", 5, 175000, 0.97), ("Coca-Cola", 2, 40000, 0.95)]
DRINK_WORDS = ("tra", "coca", "pepsi", "nuoc", "bia", "sinh to", "ca phe", "tra sua", "soda")
SAMPLE = "Lẩu với bò chia đều. Nam không ăn tôm. Pizza của Lan với Minh. Huy bao nước."
DELAY = float(os.getenv("MOCK_DELAY", "0"))  # giây, giả lập thời gian model trả lời


def _receipt(items, store_name=None) -> Receipt:
    sub = sum(t for _, _, t, _ in items)
    fee = round(sub * 0.05)
    vat = round((sub + fee) * 0.08)
    return Receipt(items=[{"name": n, "qty": q, "total": t, "confidence": c} for n, q, t, c in items],
                   service_fee=fee, vat=vat, total=sub + fee + vat, store=store_name)


def fake_ocr(image_paths):
    time.sleep(DELAY)
    paths = image_paths if isinstance(image_paths, list) else [image_paths]
    first = min(int(m.group(1)) if (m := re.search(r"_image(\d+)\.", p)) else 0 for p in paths)
    return _receipt(FOOD, "Lẩu Thái") if first == 0 else _receipt(DRINKS)


def fake_transcribe(audio_path, members=None, **kw):
    time.sleep(DELAY / 2)
    return SAMPLE


def _items_matching(words: str, receipt: Receipt) -> list[int]:
    w = norm(words)
    if "nuoc" in w or "do uong" in w:
        return [i for i, it in enumerate(receipt.items) if any(d in norm(it.name) for d in DRINK_WORDS)]
    keys = [k for k in re.split(r"\s+(?:voi|va)\s+|\s*,\s*|\s+", w) if len(k) >= 2]
    return [i for i, it in enumerate(receipt.items) if any(k in norm(it.name) for k in keys)]


def fake_parse(utterance: str, receipt: Receipt, members: list[str], **kw) -> SplitPlan:
    time.sleep(DELAY / 2)
    by = {norm(m).split(" (")[0]: m for m in members}
    who = lambda s: [by[k] for k in by if re.search(rf"(^|\s){re.escape(k)}($|\s)", norm(s))]  # noqa: E731
    plan: dict[int, list[str]] = {}
    for sent in re.split(r"[.;\n]+", utterance or ""):
        s = norm(sent)
        if not s.strip():
            continue
        if m := re.search(r"(.+?)\s+khong an\s+(.+)", s):
            out = who(m.group(1))
            for i in _items_matching(m.group(2), receipt):
                plan[i] = [x for x in plan.get(i, members) if x not in out]
        elif m := re.search(r"(.+?)\s+bao\s+(.+)", s):
            payer = who(m.group(1))
            for i in _items_matching(m.group(2), receipt):
                plan[i] = payer[:1] or members
        elif m := re.search(r"(.+?)\s+cua\s+(.+)", s):
            for i in _items_matching(m.group(1), receipt):
                plan[i] = who(m.group(2)) or members
    # câu có dấu hỏi thì AI giả hỏi lại (thử trạng thái "AI chưa chắc"), ví dụ: "Bia ai uống?"
    questions = [q.strip().capitalize() + "?" for q in re.findall(r"([^.;\n?]+)\?", utterance or "")]
    return SplitPlan(assignments=[Assignment(index=i, participants=p) for i, p in plan.items() if p], questions=questions)


def fake_reminder(payer, member, amount, title, tone, days):
    money = f"{amount:,}".replace(",", ".") + "đ"
    if tone == "lầy":
        return f"{member} ơi, {money} tiền {title} đang nằm chờ bạn đó. Ví bị khóa hay sao ấy? 😏"
    return f"{member} ơi, phần {money} của {title} nhớ gửi {payer} giúp mình nha. Cảm ơn bạn!"


def patch() -> None:
    llm.ocr_receipt = fake_ocr
    llm.transcribe = fake_transcribe
    llm.parse_split = fake_parse
    llm.write_reminder = fake_reminder


if __name__ == "__main__":
    import uvicorn

    patch()
    from app.main import app  # noqa: E402

    port = int(os.getenv("PORT", "8000"))
    threading.Timer(1.5, lambda: print(f"\n  AI GIẢ LẬP đang chạy: http://localhost:{port}  (nam / demo123)\n")).start()
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=port)
