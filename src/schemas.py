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


class Item(BaseModel):
    name: str
    qty: int = 1
    total: int  # thành tiền của dòng này
    confidence: Optional[float] = None  # 0..1, AI tự đánh giá độ chắc chắn khi đọc dòng này; thấp thì app hiện "AI chưa chắc"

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
        return to_int(v) or 1


class Receipt(BaseModel):
    items: list[Item]
    store: Optional[str] = None  # tên quán in trên hóa đơn (nếu đọc được), dùng làm tên kèo mặc định
    vat: int = 0
    service_fee: int = 0
    discount: int = 0  # số dương, sẽ được trừ đi
    total: Optional[int] = None  # tổng thanh toán in trên hóa đơn

    @field_validator("vat", "service_fee", "discount", mode="before")
    @classmethod
    def _extras(cls, v):
        return to_int(v) or 0

    @field_validator("total", mode="before")
    @classmethod
    def _total(cls, v):
        return to_int(v)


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
        out = {}
        for name, w in (v or {}).items():
            n = to_int(w)
            if n and n > 0:
                out[str(name)] = n
        return out

    @model_validator(mode="after")
    def _fill_participants(self):
        for name in self.weights:
            if name not in self.participants:
                self.participants.append(name)
        return self


class SplitPlan(BaseModel):
    assignments: list[Assignment] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)


class ShareLine(BaseModel):
    """Một dòng trong phần của một người: món nào, chịu bao nhiêu phần (share_num/share_den), bao nhiêu tiền."""
    index: int
    name: str
    share_num: int
    share_den: int
    amount: int


class PersonDetail(BaseModel):
    subtotal: int  # tiền món (chưa gồm phí, VAT, giảm giá, làm tròn)
    extras: int  # phí, VAT, giảm giá và phần làm tròn đã cộng vào
    lines: list[ShareLine] = Field(default_factory=list)


class SplitResult(BaseModel):
    per_person: dict[str, int]
    total: int
    warnings: list[str] = Field(default_factory=list)
    details: dict[str, PersonDetail] = Field(default_factory=dict)
