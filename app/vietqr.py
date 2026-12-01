"""Tạo link ảnh mã VietQR (qua dịch vụ img.vietqr.io). Người trả quét bằng app ngân hàng hoặc ví.
Lưu ý: link chứa số tài khoản và số tiền, trình duyệt sẽ tải ảnh từ bên thứ ba."""
import re
import unicodedata
from urllib.parse import quote

BASE = "https://img.vietqr.io/image"


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def valid_bank_id(bank_id: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9]{2,12}", bank_id))


def valid_account(account_no: str) -> bool:
    return bool(re.fullmatch(r"\d{6,19}", account_no))


def build_qr_url(bank_id: str, account_no: str, amount: int, info: str, account_name: str = "") -> str:
    if not valid_bank_id(bank_id) or not valid_account(account_no):
        raise ValueError("ngân hàng hoặc số tài khoản không hợp lệ")
    info = re.sub(r"[^A-Za-z0-9 \-]", "", strip_accents(info))[:50]
    url = f"{BASE}/{bank_id}-{account_no}-compact2.png?amount={int(amount)}&addInfo={quote(info)}"
    if account_name:
        url += f"&accountName={quote(strip_accents(account_name).upper())}"
    return url
