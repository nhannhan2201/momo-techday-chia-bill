"""Cấu hình đọc từ file .env (xem .env.example)."""
import os

from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("LLM_API_KEY", "")
BASE_URL = os.getenv("LLM_BASE_URL", "")  # ví dụ endpoint tương thích OpenAI của nhà cung cấp

OCR_MODEL = os.getenv("OCR_MODEL", "")      # model đọc ảnh hóa đơn
PARSE_MODEL = os.getenv("PARSE_MODEL", "")  # model hiểu câu chia
# model dự phòng khi model chính sập, quá tải hoặc trả lời hỏng (cách nhau bởi dấu phẩy; trống = mặc định, "0" = tắt)
FALLBACK_MODELS = [m.strip() for m in (os.getenv("LLM_FALLBACK_MODELS", "") or "claude-sonnet-5-5,gpt-6.1-sol").split(",")
                   if m.strip() and m.strip() != "0"]
ASR_MODEL = os.getenv("ASR_MODEL", "")      # model giọng nói thành chữ (qua endpoint tương thích OpenAI)

# Giọng nói bằng ElevenLabs Scribe: điền ELEVENLABS_API_KEY là dùng (ASR_PROVIDER trống = tự chọn)
ASR_PROVIDER = os.getenv("ASR_PROVIDER", "")  # "elevenlabs" | "openai" | trống
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "") or "scribe_v3"
ELEVENLABS_LANGUAGE = os.getenv("ELEVENLABS_LANGUAGE", "") or "vi"
ELEVENLABS_KEYTERMS = os.getenv("ELEVENLABS_KEYTERMS", "1") != "0"  # gợi ý tên người, tên món (tốn thêm 20% phí)

LOG_PATH = os.getenv("TOOL_LOG_PATH", "logs/tool_calls.jsonl")


class ConfigError(RuntimeError):
    """Thiếu cấu hình. Là lỗi thường (không phải SystemExit) để máy chủ web trả lỗi 502 thay vì dừng hẳn."""


def require(*names: str) -> None:
    """Báo lỗi rõ ràng nếu thiếu cấu hình."""
    missing = [n for n in names if not globals().get(n)]
    if missing:
        raise ConfigError(f"Thiếu cấu hình trong .env: {', '.join(missing)}")
