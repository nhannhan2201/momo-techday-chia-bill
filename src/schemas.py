"""Khuôn dữ liệu dùng chung. Mọi số tiền là số nguyên VND."""
import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator


def to_int(v):
    """Chấp nhận 120000, 120000.0, '120.000', '120,000đ'."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int(round(v))
    digits = re.sub(r"[^\d-]", "", str(v))
    return int(digits) if digits not in ("", "-") else None


def _positive_weights(v) -> dict[str, int]:
    out = {}
    for name, w in (v or {}).items():
        n = to_int(w)
        if n and n > 0:
            out[str(name)] = n
    return out


class Item(BaseModel):
    name: str
    qty: float = 1  # có thể lẻ khi tính theo ký
    total: int  # thành tiền của dòng này
    confidence: Optional[float] = None  # 0..1, AI tự đánh giá độ chắc chắn khi đọc dòng này; thấp thì app hiện "AI chưa chắc"
    bill: Optional[int] = None  # món thuộc bill thứ mấy trong kèo (từ 0). None = kèo chỉ có một bill

    @field_validator("total", mode="before")
    @classmethod
    def _total(cls, v):
        r = to_int(v)
        if r is None:
            raise ValueError("thiếu thành tiền")
        return r

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence(cls, v):
        if v in (None, ""):
            return None
        try:
            return min(1.0, max(0.0, float(str(v).replace(",", "."))))
        except ValueError:
            return None

    @field_validator("qty", mode="before")
    @classmethod
    def _qty(cls, v):
        """Món cân ký có số lượng lẻ (0,5 hay 2,03 kg). Không đọc được hoặc không dương thì coi là 1."""
        if isinstance(v, str):
            v = v.strip().replace(",", ".")
        try:
            q = round(float(v), 3)
        except (TypeError, ValueError):
            return 1
        return q if q > 0 else 1


class BillPart(BaseModel):
    """Phí, VAT, giảm giá riêng của một bill khi kèo gồm nhiều bill (mỗi bill tính phí trên món của chính nó)."""
    name: str = ""
    store: Optional[str] = None
    vat: int = 0
    service_fee: int = 0
    discount: int = 0
    total: Optional[int] = None

    @field_validator("vat", "service_fee", "discount", mode="before")
    @classmethod
    def _extras(cls, v):
        return to_int(v) or 0

    @field_validator("total", mode="before")
    @classmethod
    def _total(cls, v):
        return to_int(v) or None  # 0 nghĩa là không đọc được tổng, coi như không có


class Receipt(BaseModel):
    items: list[Item]
    store: Optional[str] = None  # tên quán in trên hóa đơn (nếu đọc được), dùng làm tên kèo mặc định
    vat: int = 0
    service_fee: int = 0
    discount: int = 0  # số dương, sẽ được trừ đi
    total: Optional[int] = None  # tổng thanh toán in trên hóa đơn
    parts: list[BillPart] = Field(default_factory=list)  # chỉ có khi gộp nhiều bill: phí từng bill, theo thứ tự Item.bill

    @field_validator("vat", "service_fee", "discount", mode="before")
    @classmethod
    def _extras(cls, v):
        return to_int(v) or 0

    @field_validator("total", mode="before")
    @classmethod
    def _total(cls, v):
        return to_int(v) or None  # 0 nghĩa là không đọc được tổng, coi như không có


class Assignment(BaseModel):
    """Món số `index` chỉ chia cho nhóm `participants`.
    `weights` (tùy chọn) là số phần của từng người, ví dụ {"An": 2, "Bình": 1} = An chịu 2/3, Bình 1/3.
    Không có `weights` thì chia đều. "Bao hết" = chỉ một người trong `participants`."""
    index: int
    participants: list[str] = Field(default_factory=list)
    weights: dict[str, int] = Field(default_factory=dict)

    @field_validator("weights", mode="before")
    @classmethod
    def _weights(cls, v):
        return _positive_weights(v)

    @model_validator(mode="after")
    def _fill_participants(self):
        for name in self.weights:
            if name not in self.participants:
                self.participants.append(name)
        return self


class BillRule(BaseModel):
    """Cả bill số `bill` (đếm từ 1, như người dùng nói "bill 1", "bill 2") chia cho `participants`.
    Món nào có Assignment riêng thì Assignment thắng."""
    bill: int
    participants: list[str] = Field(default_factory=list)
    weights: dict[str, int] = Field(default_factory=dict)

    @field_validator("bill", mode="before")
    @classmethod
    def _bill(cls, v):
        n = to_int(v)
        if n is None:
            raise ValueError("thiếu số thứ tự bill")
        return n

    @field_validator("weights", mode="before")
    @classmethod
    def _weights(cls, v):
        return _positive_weights(v)

    @model_validator(mode="after")
    def _fill_participants(self):
        for name in self.weights:
            if name not in self.participants:
                self.participants.append(name)
        return self


class SplitPlan(BaseModel):
    """Thứ tự ưu tiên khi quyết định một món chia cho ai:
    assignments (món cụ thể) > bills (cả một bill) > rest ("còn lại", mọi món chưa nhắc tới) > cả nhóm."""
    understanding: str = ""  # AI tóm tắt lại cách hiểu bằng một câu, để người dùng kiểm tra
    assignments: list[Assignment] = Field(default_factory=list)
    bills: list[BillRule] = Field(default_factory=list)
    rest: list[str] = Field(default_factory=list)  # người chia những món "còn lại"; trống = cả nhóm
    questions: list[str] = Field(default_factory=list)

    @field_validator("understanding", mode="before")
    @classmethod
    def _understanding(cls, v):
        return str(v or "").strip()

    @field_validator("rest", mode="before")
    @classmethod
    def _rest(cls, v):
        return [str(x) for x in (v or [])]


class ShareLine(BaseModel):
    """Một dòng trong phần của một người: món nào, chịu bao nhiêu phần (share_num/share_den), bao nhiêu tiền."""
    index: int
    name: str
    share_num: int
    share_den: int
    amount: int
    bill: Optional[int] = None  # món thuộc bill thứ mấy (từ 0), None = kèo một bill


class PersonDetail(BaseModel):
    subtotal: int  # tiền món (chưa gồm phí, VAT, giảm giá, làm tròn)
    extras: int  # phí, VAT, giảm giá và phần làm tròn đã cộng vào (= fees - discount + rounding)
    fees: int = 0  # phần phí phục vụ + VAT
    discount: int = 0  # phần giảm giá được trừ (số dương)
    rounding: int = 0  # phần làm tròn (người trả quán gánh phần lẻ)
    lines: list[ShareLine] = Field(default_factory=list)


class SplitResult(BaseModel):
    per_person: dict[str, int]
    total: int
    warnings: list[str] = Field(default_factory=list)
    details: dict[str, PersonDetail] = Field(default_factory=dict)
