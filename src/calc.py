"""Tính tiền bằng code thường (không dùng LLM). Tổng các phần luôn khớp từng đồng."""
import unicodedata
from math import gcd

from .schemas import PersonDetail, Receipt, ShareLine, SplitPlan, SplitResult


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


def round_half_up(amount: int, step: int) -> int:
    """Làm tròn về bội số gần nhất của `step` (nửa thì lên). 270629 -> 270600, 412950 -> 413000."""
    if step <= 1:
        return amount
    return (amount + step // 2) // step * step


def compute_split(
    receipt: Receipt,
    plan: SplitPlan,
    members: list[str],
    payer: str | None = None,
    round_to: int = 100,
    extras_by_share: bool = True,
) -> SplitResult:
    """Tính tiền từng người.

    Nếu có `payer` (người đã trả quán, cũng là người nhận tiền): mọi người khác được làm tròn đến
    `round_to` đồng, còn `payer` gánh phần lẻ nên tổng vẫn khớp từng đồng với hóa đơn.
    Không có `payer` thì không làm tròn (chia chính xác từng đồng)."""
    warnings: list[str] = []
    members = list(dict.fromkeys(m.strip() for m in members if m.strip()))
    if not members:
        raise ValueError("cần ít nhất một thành viên")
    by_norm = {norm(m): m for m in members}

    # món nào chia cho ai, mỗi người mấy phần: {chỉ số món: {người: số phần}}
    chosen: dict[int, dict[str, int]] = {}
    for a in plan.assignments:
        if not 0 <= a.index < len(receipt.items):
            warnings.append(f"Bỏ qua món số {a.index}: không có trong hóa đơn")
            continue
        people: dict[str, int] = {}
        for name in a.participants:
            canon = by_norm.get(norm(name))
            if canon is None:
                warnings.append(f"Tên '{name}' không có trong nhóm")
            else:
                people.setdefault(canon, 1)
        for name, w in a.weights.items():
            canon = by_norm.get(norm(name))
            if canon is not None:
                people[canon] = w
        if people:
            chosen[a.index] = people
        else:
            warnings.append(f"Món '{receipt.items[a.index].name}' không xác định được người chia, chia cho cả nhóm")

    subtotal = {m: 0 for m in members}
    lines: dict[str, list[ShareLine]] = {m: [] for m in members}
    for i, item in enumerate(receipt.items):
        weights = chosen.get(i) or {m: 1 for m in members}
        total_w = sum(weights.values())
        for p, v in distribute(item.total, weights).items():
            subtotal[p] += v
            g = gcd(weights[p], total_w)
            lines[p].append(
                ShareLine(index=i, name=item.name, share_num=weights[p] // g, share_den=total_w // g, amount=v)
            )

    # VAT, phí phục vụ, giảm giá chia theo tỷ lệ phần món của từng người (hoặc chia đều nếu tắt extras_by_share)
    extras = receipt.vat + receipt.service_fee - receipt.discount
    per_person = dict(subtotal)
    if extras:
        by_share = extras_by_share and any(v > 0 for v in subtotal.values())
        weights = subtotal if by_share else {m: 1 for m in members}
        for p, v in distribute(extras, weights).items():
            per_person[p] += v

    total = sum(per_person.values())

    if payer is not None:
        payer_name = by_norm.get(norm(payer))
        if payer_name is None:
            warnings.append(f"Người trả quán '{payer}' không có trong nhóm, không làm tròn")
        elif round_to > 1:
            for p in members:
                if p != payer_name:
                    per_person[p] = round_half_up(per_person[p], round_to)
            per_person[payer_name] = total - sum(v for p, v in per_person.items() if p != payer_name)
            if per_person[payer_name] < 0:
                warnings.append(f"Sau khi làm tròn, phần của {payer_name} bị âm, nên kiểm tra lại")

    if receipt.total is not None and receipt.total != total:
        warnings.append(
            f"Tổng tính được {total:,}đ khác tổng trên hóa đơn {receipt.total:,}đ, nên kiểm tra lại"
        )
    details = {
        m: PersonDetail(subtotal=subtotal[m], extras=per_person[m] - subtotal[m], lines=lines[m]) for m in members
    }
    return SplitResult(per_person=per_person, total=total, warnings=warnings, details=details)
