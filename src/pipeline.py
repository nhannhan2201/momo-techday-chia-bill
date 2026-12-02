"""Ghép các bước. Ảnh và giọng nói chạy song song, sau đó hiểu câu chia và tính tiền.
Nếu Model 2 có câu hỏi, kết quả trả về kèm `questions` và người dùng phải trả lời trước khi tin số tiền."""
from concurrent.futures import ThreadPoolExecutor

from . import llm
from .calc import compute_split
from .schemas import Receipt, SplitPlan, SplitResult

DEFAULT_UTTERANCE = "chia đều"


def merge_receipts(receipts: list[Receipt]) -> Receipt:
    """Gộp nhiều bill của một kèo thành một hóa đơn. Món được đánh số lại từ 0 theo thứ tự bill."""
    if len(receipts) == 1:
        return receipts[0]
    totals = [r.total for r in receipts]
    return Receipt(
        items=[it for r in receipts for it in r.items],
        vat=sum(r.vat for r in receipts),
        service_fee=sum(r.service_fee for r in receipts),
        discount=sum(r.discount for r in receipts),
        total=sum(totals) if all(t is not None for t in totals) else None,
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
    """`calc_opts`: round_to, extras_by_share (theo cài đặt của người tạo kèo)."""
    plan: SplitPlan = llm.parse_split(utterance, receipt, members)
    result: SplitResult = compute_split(receipt, plan, members, payer=payer, **calc_opts)
    return {"plan": plan, "result": result, "questions": plan.questions}


def run_case(image: str, members: list[str], text: str | None = None, audio: str | None = None) -> dict:
    receipt, utterance = read_inputs(image, members, text=text, audio=audio)
    out = split_bill(receipt, utterance, members)
    return {"receipt": receipt, "utterance": utterance, **out}
