"""Ba lời gọi model: đọc hóa đơn, giọng nói thành chữ, hiểu câu chia.
Dùng SDK openai với endpoint tương thích OpenAI. Mọi lần gọi đều được ghi vào file log."""
import base64
import json
import mimetypes
import re
import time
from pathlib import Path

from openai import OpenAI

from . import config, prompts, rules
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


_DOWN = ("503", "502", "504", "429", "overloaded", "unavailable", "timeout", "timed out", "connection")


def models_for(model: str) -> list[str]:
    """Model chính trước, rồi các model dự phòng (LLM_FALLBACK_MODELS). Dự phòng chỉ dùng khi model chính lỗi."""
    return [model] + [m for m in config.FALLBACK_MODELS if m and m != model]


def _chat_json(tool: str, model: str, messages: list, log_input, schema_cls, retries: int = 1):
    """Gọi model, ép về khuôn dữ liệu. JSON hỏng hoặc trả lời rỗng thì hỏi lại một lần kèm lời nhắc;
    model sập, quá tải hoặc vẫn hỏng thì chuyển sang model dự phòng. Model chính chạy tốt thì không đổi gì."""
    config.require("BASE_URL")
    started = time.time()
    last_err = None
    raws: list[str] = []  # câu trả lời gốc của các lần hỏng, ghi vào log để biết model đã nói gì
    tried: list[str] = []
    for m in models_for(model):
        tried.append(m)
        msgs = list(messages)
        for _ in range(retries + 1):
            raw = None
            try:
                resp = _client().chat.completions.create(model=m, messages=msgs, temperature=0)
                raw = resp.choices[0].message.content or ""
                data = schema_cls.model_validate(extract_json(raw))
                note = {"fallback_from": tried[:-1]} if len(tried) > 1 else {}
                _log(tool, m, {**log_input, **note} if isinstance(log_input, dict) else log_input,
                     out=data.model_dump(), started=started)
                return data
            except Exception as e:  # noqa: BLE001 - ghi lại mọi lỗi để gỡ rối
                last_err = e
                if raw is None:
                    if any(k in str(e).lower() for k in _DOWN):
                        break  # model sập hoặc quá tải: hỏi lại ngay cũng vô ích, sang model dự phòng
                    continue
                raws.append(f"[{m}] {raw[:2000]}")
                # lần sau nhắc lại khuôn thay vì hỏi y hệt: model hay trả lời bằng chữ khi ảnh khó đọc
                msgs = list(messages) + [
                    {"role": "assistant", "content": raw[:2000] or "(trống)"},
                    {"role": "user", "content": prompts.JSON_ONLY_RETRY},
                ]
    _log(tool, model, {**log_input, "tried": tried} if isinstance(log_input, dict) else log_input,
         out={"raw": raws} if raws else None, error=str(last_err), started=started)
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
    receipt = _chat_json("read_receipt", config.OCR_MODEL, messages, {"images": paths}, Receipt)
    fixed, note = rules.reconcile_receipt(receipt)  # luật sau AI: lấy tổng in trên bill làm gốc
    if note:
        _log("reconcile_receipt", "rules", {"images": paths}, out={"note": note, "vat": fixed.vat,
                                                                    "service_fee": fixed.service_fee}, started=time.time())
    return fixed


def asr_provider() -> str:
    """'elevenlabs' hoặc 'openai' (endpoint tương thích OpenAI như ViLao). ASR_PROVIDER trống thì
    tự chọn ElevenLabs khi đã điền ELEVENLABS_API_KEY."""
    p = config.ASR_PROVIDER.strip().lower()
    if p in ("elevenlabs", "openai"):
        return p
    return "elevenlabs" if config.ELEVENLABS_API_KEY else "openai"


def transcribe(audio_path: str, members: list[str] | None = None, terms: list[str] | None = None,
               provider: str | None = None) -> str:
    """Nghe audio ra chữ. `members` (tên người) và `terms` (tên món...) dùng để gợi ý cho model.
    Nhà cung cấp không nhận gợi ý thì tự thử lại không có gợi ý."""
    if (provider or asr_provider()) == "elevenlabs":
        return _transcribe_elevenlabs(audio_path, list(members or []) + list(terms or []))
    return _transcribe_openai(audio_path, members)


ELEVENLABS_URL = "https://api.elevenlabs.io/v1/speech-to-text"


def _transcribe_elevenlabs(audio_path: str, keyterms: list[str]) -> str:
    """ElevenLabs Scribe (POST /v1/speech-to-text, header xi-api-key). `keyterms` giúp nghe đúng tên người, tên món
    (ElevenLabs tính thêm 20% phí cho lần gọi có keyterms). Đặt ELEVENLABS_KEYTERMS=0 để tắt."""
    import httpx

    config.require("ELEVENLABS_API_KEY")
    model = config.ELEVENLABS_MODEL
    started = time.time()
    terms = rules.clean_terms(keyterms) if config.ELEVENLABS_KEYTERMS else []
    log_in = {"audio": audio_path, "provider": "elevenlabs", "keyterms": terms}
    mime = mimetypes.guess_type(audio_path)[0] or "application/octet-stream"
    last_err = None
    for use_terms in ([True, False] if terms else [False]):
        data: dict = {"model_id": model, "language_code": config.ELEVENLABS_LANGUAGE, "tag_audio_events": "false"}
        if use_terms:
            data["keyterms"] = terms  # httpx gửi danh sách thành nhiều trường "keyterms" lặp lại
        try:
            with open(audio_path, "rb") as f:
                r = httpx.post(
                    ELEVENLABS_URL, headers={"xi-api-key": config.ELEVENLABS_API_KEY}, data=data,
                    files={"file": (Path(audio_path).name, f, mime)}, timeout=90,
                )
            if r.status_code >= 400:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
            text = (r.json().get("text") or "").strip()
            _log("transcribe", f"elevenlabs/{model}", {**log_in, "used_keyterms": use_terms}, out=text, started=started)
            return text
        except Exception as e:  # noqa: BLE001
            last_err = e
            if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                break  # sai key hoặc hết lượt: thử lại không gợi ý cũng vô ích
    _log("transcribe", f"elevenlabs/{model}", log_in, error=str(last_err), started=started)
    raise RuntimeError(f"transcribe (ElevenLabs) lỗi: {last_err}") from last_err


def _transcribe_openai(audio_path: str, members: list[str] | None = None) -> str:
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


def parse_payload(utterance: str, receipt: Receipt, members: list[str], speaker: str | None = None) -> dict:
    """Dữ liệu gửi cho model hiểu câu chia. Kèo nhiều bill thì mỗi món ghi rõ thuộc bill số mấy (đếm từ 1)."""
    multi = len(receipt.parts) > 1 and all(it.bill is not None for it in receipt.items)
    items = []
    for i, it in enumerate(receipt.items):
        row = {"index": i, "name": it.name, "total": it.total}
        if multi:
            row["bill"] = it.bill + 1
        items.append(row)
    payload: dict = {"items": items}
    if multi:
        payload["bills"] = [
            {"bill": b + 1, "name": p.name or f"Bill {b + 1}", "store": p.store,
             "items": [i for i, it in enumerate(receipt.items) if it.bill == b]}
            for b, p in enumerate(receipt.parts)
        ]
    payload["members"] = members
    if speaker:
        payload["speaker"] = speaker
    payload["utterance"] = utterance
    return payload


def parse_split(utterance: str, receipt: Receipt, members: list[str], speaker: str | None = None) -> SplitPlan:
    config.require("PARSE_MODEL")
    payload = parse_payload(utterance, receipt, members, speaker)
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
    last_err = None
    for m in models_for(config.PARSE_MODEL):  # model chính lỗi thì thử model dự phòng
        try:
            resp = _client().chat.completions.create(model=m, messages=messages, temperature=0.8)
            text = (resp.choices[0].message.content or "").strip().strip('"').strip()
            if not text:
                raise ValueError("model trả về rỗng")
            _log("write_reminder", m, payload, out=text, started=started)
            return text
        except Exception as e:  # noqa: BLE001
            last_err = e
    _log("write_reminder", config.PARSE_MODEL, payload, error=str(last_err), started=started)
    raise RuntimeError(f"write_reminder lỗi: {last_err}") from last_err
