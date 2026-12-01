"""Khuôn dữ liệu dùng chung. Mọi số tiền là số nguyên VND."""
import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator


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

    @field_validator("total", mode="before")
    @classmethod
    def _total(cls, v):
        r = to_int(v)
        if r is None:
            raise ValueError("thiếu thành tiền")
        return r

    @field_validator("qty", mode="before")
    @classmethod
    def _qty(cls, v):
        return to_int(v) or 1


class Receipt(BaseModel):
    items: list[Item]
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
    """Món số `index` chỉ chia cho nhóm `participants`."""
    index: int
    participants: list[str]


class SplitPlan(BaseModel):
    assignments: list[Assignment] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)


class SplitResult(BaseModel):
    per_person: dict[str, int]
    total: int
    warnings: list[str] = Field(default_factory=list)
