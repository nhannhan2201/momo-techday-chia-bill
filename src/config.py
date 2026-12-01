"""Cấu hình đọc từ file .env (xem .env.example)."""
import os

from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("LLM_API_KEY", "")
BASE_URL = os.getenv("LLM_BASE_URL", "")  # ví dụ endpoint tương thích OpenAI của nhà cung cấp

OCR_MODEL = os.getenv("OCR_MODEL", "")      # model đọc ảnh hóa đơn
PARSE_MODEL = os.getenv("PARSE_MODEL", "")  # model hiểu câu chia
ASR_MODEL = os.getenv("ASR_MODEL", "")      # model giọng nói thành chữ

LOG_PATH = os.getenv("TOOL_LOG_PATH", "logs/tool_calls.jsonl")


def require(*names: str) -> None:
    """Báo lỗi rõ ràng nếu thiếu cấu hình."""
    missing = [n for n in names if not globals().get(n)]
    if missing:
        raise SystemExit(f"Thiếu cấu hình trong .env: {', '.join(missing)}")
