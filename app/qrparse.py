"""Đọc ảnh mã QR (OpenCV) và phân tích nội dung VietQR (chuẩn EMVCo/NAPAS). Không dùng model AI.

Cấu trúc theo hiểu biết về chuẩn VietQR: tag 38 chứa GUID NAPAS (A000000727), bên trong có
mã ngân hàng (BIN) và số tài khoản. Cần thử thêm với mã QR thật của nhiều ngân hàng."""
from dataclasses import dataclass

import cv2
import numpy as np

NAPAS_GUID = "A000000727"


@dataclass
class VietQR:
    bin: str
    account_no: str
    account_name: str = ""
    amount: int | None = None
    info: str = ""


def crc16(s: str) -> str:
    """CRC-16/CCITT-FALSE, dùng cho tag 63 của mã QR."""
    crc = 0xFFFF
    for b in s.encode():
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def _parse_tlv(s: str) -> dict[str, str]:
    out, i = {}, 0
    while i < len(s):
        if i + 4 > len(s) or not s[i + 2 : i + 4].isdigit():
            raise ValueError("nội dung mã QR không đúng định dạng")
        tag, n = s[i : i + 2], int(s[i + 2 : i + 4])
        value = s[i + 4 : i + 4 + n]
        if len(value) != n:
            raise ValueError("nội dung mã QR bị cắt cụt")
        out[tag] = value
        i += 4 + n
    return out


def build_payload(bin_: str, account_no: str, amount: int | None = None, info: str = "", name: str = "") -> str:
    """Dựng nội dung mã VietQR (dùng để kiểm thử, và có thể tự tạo mã sau này)."""
    inner = _tlv("00", bin_) + _tlv("01", account_no)
    body = (
        _tlv("00", "01")
        + _tlv("01", "12" if amount else "11")
        + _tlv("38", _tlv("00", NAPAS_GUID) + _tlv("01", inner) + _tlv("02", "QRIBFTTA"))
        + _tlv("53", "704")
        + (_tlv("54", str(int(amount))) if amount else "")
        + _tlv("58", "VN")
        + (_tlv("59", name) if name else "")
        + (_tlv("62", _tlv("08", info)) if info else "")
        + "6304"
    )
    return body + crc16(body)


def with_amount(payload: str, amount: int, info: str = "") -> str:
    """Từ nội dung một mã VietQR có sẵn, tạo mã mới cùng tài khoản nhưng có số tiền (và nội dung).
    Giữ nguyên các trường gốc của người nhận, chỉ đổi: kiểu mã (động), số tiền, nội dung, rồi tính lại CRC."""
    parse_vietqr(payload)  # kiểm tra hợp lệ (gồm CRC) trước khi dùng
    items = dict(_parse_tlv(payload.strip()))
    items.pop("63", None)
    items["01"] = "12"
    items["54"] = str(int(amount))
    # giữ nguyên các mã tham chiếu gốc trong tag 62 (ví dụ của MoMo), chỉ thêm hoặc đổi nội dung (08)
    extra = _parse_tlv(items["62"]) if "62" in items else {}
    if info:
        extra["08"] = info
    if extra:
        items["62"] = "".join(_tlv(t, extra[t]) for t in sorted(extra))
    body = "".join(_tlv(t, items[t]) for t in sorted(items)) + "6304"
    return body + crc16(body)


def parse_vietqr(payload: str) -> VietQR:
    payload = payload.strip()
    if len(payload) < 8 or payload[-8:-4] != "6304":
        raise ValueError("Đây không phải mã QR thanh toán (VietQR)")
    if crc16(payload[:-4]) != payload[-4:].upper():
        raise ValueError("Mã QR bị lỗi hoặc đã bị chỉnh sửa (sai mã kiểm tra CRC)")
    top = _parse_tlv(payload)
    if "38" not in top:
        raise ValueError("Không phải mã VietQR chuyển tới tài khoản ngân hàng")
    acc = _parse_tlv(top["38"])
    if acc.get("00") != NAPAS_GUID:
        raise ValueError("Không phải mã VietQR của NAPAS")
    if acc.get("02", "QRIBFTTA") != "QRIBFTTA":
        raise ValueError("Mã QR này chuyển tới số thẻ, chưa được hỗ trợ")
    inner = _parse_tlv(acc.get("01", ""))
    if not inner.get("00") or not inner.get("01"):
        raise ValueError("Mã QR thiếu ngân hàng hoặc số tài khoản")
    info = ""
    if "62" in top:
        info = _parse_tlv(top["62"]).get("08", "")
    amount = int(top["54"].split(".")[0]) if top.get("54", "").split(".")[0].isdigit() else None
    return VietQR(bin=inner["00"], account_no=inner["01"], account_name=top.get("59", ""), amount=amount, info=info)


def decode_qr_bytes(data: bytes) -> str:
    """Đọc nội dung chữ từ ảnh có mã QR. Thử vài cách xử lý ảnh nếu ảnh khó đọc."""
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Không mở được ảnh")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    big = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    attempts = [
        img,
        gray,
        big,
        cv2.adaptiveThreshold(big, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10),
    ]
    detector = cv2.QRCodeDetector()
    for a in attempts:
        text, _, _ = detector.detectAndDecode(a)
        if text:
            return text
    raise ValueError("Không đọc được mã QR trong ảnh. Hãy chụp gần, thẳng, đủ sáng hoặc nhập tay")


def read_vietqr_image(data: bytes) -> VietQR:
    return parse_vietqr(decode_qr_bytes(data))
