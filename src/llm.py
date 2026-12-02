"""Ba lời gọi model: đọc hóa đơn, giọng nói thành chữ, hiểu câu chia.
Dùng SDK openai với endpoint tương thích OpenAI. Mọi lần gọi đều được ghi vào file log."""
import base64
import json
import mimetypes
import re
import time
from pathlib import Path

from openai import OpenAI

from . import config, prompts
from .schemas import Receipt, SplitPlan


def _client() -> OpenAI:
    config.require("API_KEY")
    return OpenAI(api_key=config.API_KEY, base_url=config.BASE_URL or None, timeout=90)


def _log(tool: str, model: str, inp, out=None, error=None, started: float = 0.0) -> None:
    path = Path(config.LOG_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tool": tool,
        "model": model,
        "ms": int((time.time() - started) * 1000),
        "input": inp,
        "output": out,
        "error": error,
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def extract_json(text: str) -> dict:
    """Lấy JSON từ câu trả lời, kể cả khi model bọc trong ```json ... ```."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("model không trả về JSON")
    return json.loads(text[start : end + 1])


def _chat_json(tool: str, model: str, messages: list, log_input, schema_cls, retries: int = 1):
    """Gọi model, ép về khuôn dữ liệu, thử lại một lần nếu JSON hỏng."""
    config.require("BASE_URL")
    started = time.time()
    last_err = None
    for _ in range(retries + 1):
        try:
            resp = _client().chat.completions.create(model=model, messages=messages, temperature=0)
            raw = resp.choices[0].message.content or ""
            data = schema_cls.model_validate(extract_json(raw))
            _log(tool, model, log_input, out=data.model_dump(), started=started)
            return data
        except Exception as e:  # noqa: BLE001 - ghi lại mọi lỗi để gỡ rối
            last_err = e
    _log(tool, model, log_input, error=str(last_err), started=started)
    raise RuntimeError(f"{tool} lỗi: {last_err}") from last_err


def ocr_receipt(image_paths: str | list[str]) -> Receipt:
    """Đọc một hóa đơn. Hóa đơn dài chụp nhiều ảnh thì truyền cả danh sách, model gộp thành một hóa đơn."""
    config.require("OCR_MODEL")
    paths = [image_paths] if isinstance(image_paths, str) else list(image_paths)
    if not paths:
        raise ValueError("cần ít nhất một ảnh hóa đơn")
    parts: list[dict] = [{"type": "text", "text": prompts.OCR_USER if len(paths) == 1 else prompts.OCR_USER_MULTI}]
    for path in paths:
        mime = mimetypes.guess_type(path)[0] or "image/jpeg"
        b64 = base64.b64encode(Path(path).read_bytes()).decode()
        parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
    messages = [
        {"role": "system", "content": prompts.OCR_SYSTEM},
        {"role": "user", "content": parts},
    ]
    return _chat_json("read_receipt", config.OCR_MODEL, messages, {"images": paths}, Receipt)


def transcribe(audio_path: str, members: list[str] | None = None) -> str:
    """Nghe audio ra chữ. Nếu có danh sách thành viên thì gợi ý tên cho model; nếu nhà cung cấp
    không nhận gợi ý thì tự thử lại không có gợi ý."""
    config.require("ASR_MODEL", "BASE_URL")
    started = time.time()
    hint = f"Tên người trong nhóm: {', '.join(members)}." if members else None
    log_in = {"audio": audio_path, "hint": hint}
    attempts = [hint, None] if hint else [None]
    last_err = None
    for h in attempts:
        try:
            extra = {"prompt": h} if h else {}
            with open(audio_path, "rb") as f:
                r = _client().audio.transcriptions.create(
                    model=config.ASR_MODEL, file=f, language="vi", **extra
                )
            _log("transcribe", config.ASR_MODEL, {**log_in, "used_hint": bool(h)}, out=r.text, started=started)
            return r.text
        except Exception as e:  # noqa: BLE001
            last_err = e
    _log("transcribe", config.ASR_MODEL, log_in, error=str(last_err), started=started)
    raise RuntimeError(f"transcribe lỗi: {last_err}") from last_err


def parse_split(utterance: str, receipt: Receipt, members: list[str]) -> SplitPlan:
    config.require("PARSE_MODEL")
    payload = {
        "items": [{"index": i, "name": it.name, "total": it.total} for i, it in enumerate(receipt.items)],
        "members": members,
        "utterance": utterance,
    }
    messages = [
        {"role": "system", "content": prompts.PARSE_SYSTEM},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    return _chat_json("parse_split", config.PARSE_MODEL, messages, payload, SplitPlan)


def write_reminder(payer: str, member: str, amount: int, title: str, tone: str, days: int) -> str:
    """Viết lời nhắc trả tiền. `tone`: 'khéo' hoặc 'lầy'. Chỉ viết lời, số tiền do code truyền vào."""
    config.require("PARSE_MODEL")
    payload = {
        "nguoi_nhac": payer, "nguoi_duoc_nhac": member, "so_tien": f"{amount:,}".replace(",", ".") + "đ",
        "ten_keo": title, "kieu": tone, "so_ngay_chua_tra": days,
    }
    started = time.time()
    messages = [
        {"role": "system", "content": prompts.REMIND_SYSTEM},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    try:
        resp = _client().chat.completions.create(model=config.PARSE_MODEL, messages=messages, temperature=0.8)
        text = (resp.choices[0].message.content or "").strip().strip('"').strip()
        if not text:
            raise ValueError("model trả về rỗng")
        _log("write_reminder", config.PARSE_MODEL, payload, out=text, started=started)
        return text
    except Exception as e:  # noqa: BLE001
        _log("write_reminder", config.PARSE_MODEL, payload, error=str(e), started=started)
        raise RuntimeError(f"write_reminder lỗi: {e}") from e
