"""Ghép các bước. Ảnh và giọng nói chạy song song, sau đó hiểu câu chia và tính tiền.
Nếu Model 2 có câu hỏi, kết quả trả về kèm `questions` và người dùng phải trả lời trước khi tin số tiền."""
from concurrent.futures import ThreadPoolExecutor

from . import llm
from .calc import compute_split
from .schemas import Receipt, SplitPlan, SplitResult

DEFAULT_UTTERANCE = "chia đều"


def read_inputs(
    image: str, members: list[str], text: str | None = None, audio: str | None = None
) -> tuple[Receipt, str]:
    """Đọc ảnh hóa đơn và lấy câu chia (từ chữ, hoặc nghe từ audio). Hai việc chạy song song."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_receipt = pool.submit(llm.ocr_receipt, image)
        f_text = pool.submit(llm.transcribe, audio, members) if (audio and not text) else None
        receipt = f_receipt.result()
        utterance = text or (f_text.result() if f_text else DEFAULT_UTTERANCE)
    return receipt, utterance


def split_bill(receipt: Receipt, utterance: str, members: list[str]) -> dict:
    plan: SplitPlan = llm.parse_split(utterance, receipt, members)
    result: SplitResult = compute_split(receipt, plan, members)
    return {"plan": plan, "result": result, "questions": plan.questions}


def run_case(image: str, members: list[str], text: str | None = None, audio: str | None = None) -> dict:
    receipt, utterance = read_inputs(image, members, text=text, audio=audio)
    out = split_bill(receipt, utterance, members)
    return {"receipt": receipt, "utterance": utterance, **out}
