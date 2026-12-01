"""Danh sách ngân hàng phổ biến và mã BIN (theo hiểu biết của mình về chuẩn VietQR/NAPAS, chưa đối chiếu với danh sách
chính thức, cần kiểm tra lại trước khi nộp). Người dùng cũng có thể nhập thẳng mã BIN 6 chữ số."""
import re

MOMO_BIN = "971025"  # ví MoMo: chỉ nhận qua mã QR chụp, không cho nhập tay (chưa kiểm chứng nhập tay chạy được)

BANKS: list[tuple[str, str, str]] = [
    ("VCB", "Vietcombank", "970436"),
    ("TCB", "Techcombank", "970407"),
    ("MB", "MB Bank", "970422"),
    ("ACB", "ACB", "970416"),
    ("VPB", "VPBank", "970432"),
    ("BIDV", "BIDV", "970418"),
    ("CTG", "VietinBank", "970415"),
    ("TPB", "TPBank", "970423"),
    ("STB", "Sacombank", "970403"),
    ("HDB", "HDBank", "970437"),
    ("VIB", "VIB", "970441"),
    ("SHB", "SHB", "970443"),
    ("OCB", "OCB", "970448"),
    ("MSB", "MSB", "970426"),
    ("SCB", "SCB", "970429"),
    ("EIB", "Eximbank", "970431"),
    ("LPB", "LPBank", "970449"),
    ("SEAB", "SeABank", "970440"),
    ("VBA", "Agribank", "970405"),
]
_BY_CODE = {c: b for c, _, b in BANKS}
_NAME = {b: n for _, n, b in BANKS} | {MOMO_BIN: "Ví MoMo"}


def to_bin(value: str) -> str | None:
    """Đổi mã ngắn (VCB, MB...) hoặc BIN 6 số thành BIN. Không nhận ra thì trả None."""
    v = (value or "").strip()
    if re.fullmatch(r"\d{6}", v):
        return v
    return _BY_CODE.get(v.upper())


def bank_name(bin_: str) -> str:
    return _NAME.get(bin_, f"Ngân hàng {bin_}")
