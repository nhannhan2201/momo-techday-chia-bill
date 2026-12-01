"""Tính tiền bằng code thường (không dùng LLM). Tổng các phần luôn khớp từng đồng."""
import unicodedata

from .schemas import Receipt, SplitPlan, SplitResult


def norm(s: str) -> str:
    """Bỏ dấu, hạ chữ thường để so khớp tên: 'Nhân' == 'nhan'."""
    s = unicodedata.normalize("NFD", s.strip().lower().replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def distribute(amount: int, weights: dict[str, int]) -> dict[str, int]:
    """Chia `amount` theo tỷ lệ `weights`, phần dư chia theo phương pháp phần dư lớn nhất."""
    weights = {k: v for k, v in weights.items() if v > 0}
    if not weights:
        raise ValueError("không có ai để chia")
    sign = -1 if amount < 0 else 1
    a = abs(amount)
    tw = sum(weights.values())
    base = {k: a * w // tw for k, w in weights.items()}
    remainder = a - sum(base.values())
    order = sorted(weights, key=lambda k: (-(a * weights[k] % tw), k))
    for k in order[:remainder]:
        base[k] += 1
    return {k: sign * v for k, v in base.items()}


def compute_split(receipt: Receipt, plan: SplitPlan, members: list[str]) -> SplitResult:
    warnings: list[str] = []
    members = list(dict.fromkeys(m.strip() for m in members if m.strip()))
    if not members:
        raise ValueError("cần ít nhất một thành viên")
    by_norm = {norm(m): m for m in members}

    # món nào chia cho ai
    chosen: dict[int, list[str]] = {}
    for a in plan.assignments:
        if not 0 <= a.index < len(receipt.items):
            warnings.append(f"Bỏ qua món số {a.index}: không có trong hóa đơn")
            continue
        people = []
        for name in a.participants:
            canon = by_norm.get(norm(name))
            if canon is None:
                warnings.append(f"Tên '{name}' không có trong nhóm")
            elif canon not in people:
                people.append(canon)
        if people:
            chosen[a.index] = people
        else:
            warnings.append(f"Món '{receipt.items[a.index].name}' không xác định được người chia, chia cho cả nhóm")

    subtotal = {m: 0 for m in members}
    for i, item in enumerate(receipt.items):
        people = chosen.get(i, members)
        for p, v in distribute(item.total, {p: 1 for p in people}).items():
            subtotal[p] += v

    # VAT, phí phục vụ, giảm giá chia theo tỷ lệ phần món của từng người
    extras = receipt.vat + receipt.service_fee - receipt.discount
    per_person = dict(subtotal)
    if extras:
        weights = subtotal if any(v > 0 for v in subtotal.values()) else {m: 1 for m in members}
        for p, v in distribute(extras, weights).items():
            per_person[p] += v

    total = sum(per_person.values())
    if receipt.total is not None and receipt.total != total:
        warnings.append(
            f"Tổng tính được {total:,}đ khác tổng trên hóa đơn {receipt.total:,}đ, nên kiểm tra lại"
        )
    return SplitResult(per_person=per_person, total=total, warnings=warnings)
