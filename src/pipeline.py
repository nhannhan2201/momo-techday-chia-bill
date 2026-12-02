"""Ghép các bước. Ảnh và giọng nói chạy song song, sau đó hiểu câu chia và tính tiền.
Nếu Model 2 có câu hỏi, kết quả trả về kèm `questions` và người dùng phải trả lời trước khi tin số tiền."""
from concurrent.futures import ThreadPoolExecutor

from . import llm
from .calc import compute_split
from .rules import check_plan
from .schemas import BillPart, Receipt, SplitPlan, SplitResult

DEFAULT_UTTERANCE = "chia đều"


def merge_receipts(receipts: list[Receipt], names: list[str] | None = None) -> Receipt:
    """Gộp nhiều bill của một kèo thành một hóa đơn. Món được đánh số lại từ 0 theo thứ tự bill.
    Mỗi món nhớ mình thuộc bill nào (`Item.bill`), và phí/VAT/giảm giá của từng bill được giữ riêng
    trong `parts` để mỗi bill chỉ chia phí cho những người có món trong bill đó."""
    if len(receipts) == 1:
        return receipts[0].model_copy(update={"parts": []})
    totals = [r.total for r in receipts]
    return Receipt(
        items=[it.model_copy(update={"bill": b}) for b, r in enumerate(receipts) for it in r.items],
        store=next((r.store for r in receipts if r.store), None),
        vat=sum(r.vat for r in receipts),
        service_fee=sum(r.service_fee for r in receipts),
        discount=sum(r.discount for r in receipts),
        total=sum(totals) if all(t is not None for t in totals) else None,
        parts=[
            BillPart(
                name=(names[b] if names and b < len(names) and names[b] else f"Bill {b + 1}"),
                store=r.store, vat=r.vat, service_fee=r.service_fee, discount=r.discount, total=r.total,
            )
            for b, r in enumerate(receipts)
        ],
    )


def _as_bills(image: str | list) -> list[list[str]]:
    """'a.jpg' -> [['a.jpg']]; ['a.jpg','b.jpg'] -> [['a.jpg','b.jpg']] (một bill nhiều ảnh);
    [['a.jpg'],['b.jpg']] -> hai bill."""
    if isinstance(image, str):
        return [[image]]
    if image and all(isinstance(x, str) for x in image):
        return [list(image)]
    return [list(b) for b in image]


def read_all(
    image: str | list, members: list[str], text: str | None = None, audio: str | None = None
) -> tuple[list[Receipt], str]:
    """Đọc mọi bill (mỗi bill có thể nhiều ảnh) và lấy câu chia (từ chữ, hoặc nghe từ audio). Chạy song song."""
    bills = _as_bills(image)
    with ThreadPoolExecutor(max_workers=min(6, len(bills) + 1)) as pool:
        f_receipts = [pool.submit(llm.ocr_receipt, b if len(b) > 1 else b[0]) for b in bills]
        f_text = pool.submit(llm.transcribe, audio, members) if (audio and not text) else None
        receipts = [f.result() for f in f_receipts]
        utterance = text or (f_text.result() if f_text else DEFAULT_UTTERANCE)
    return receipts, utterance


def read_inputs(
    image: str | list, members: list[str], text: str | None = None, audio: str | None = None
) -> tuple[Receipt, str]:
    """Như read_all nhưng trả về một hóa đơn đã gộp (món đánh số liên tục qua các bill)."""
    receipts, utterance = read_all(image, members, text=text, audio=audio)
    return merge_receipts(receipts), utterance


def split_bill(receipt: Receipt, utterance: str, members: list[str], payer: str | None = None, **calc_opts) -> dict:
    """`calc_opts`: round_to, extras_by_share (theo cài đặt của người tạo kèo).
    `payer` cũng là người đang nói, nên "tôi", "mình" trong câu chia là người này."""
    plan: SplitPlan = llm.parse_split(utterance, receipt, members, speaker=payer)
    plan = check_plan(plan, utterance, receipt, members, speaker=payer)  # luật kiểm tra sau AI: thấy nghi thì hỏi lại
    result: SplitResult = compute_split(receipt, plan, members, payer=payer, **calc_opts)
    return {"plan": plan, "result": result, "questions": plan.questions}


def run_case(image: str, members: list[str], text: str | None = None, audio: str | None = None) -> dict:
    receipt, utterance = read_inputs(image, members, text=text, audio=audio)
    out = split_bill(receipt, utterance, members)
    return {"receipt": receipt, "utterance": utterance, **out}
