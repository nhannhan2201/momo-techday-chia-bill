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
    everyone = {m: 1 for m in members}

    def resolve(participants: list[str], weights: dict[str, int], what: str) -> dict[str, int]:
        """Tên do AI trả -> {tên thành viên: số phần}. Tên lạ thì cảnh báo và bỏ qua."""
        people: dict[str, int] = {}
        for name in participants:
            canon = by_norm.get(norm(name))
            if canon is None:
                warnings.append(f"Tên '{name}' ({what}) không có trong nhóm")
            else:
                people.setdefault(canon, 1)
        for name, w in weights.items():
            canon = by_norm.get(norm(name))
            if canon is not None:
                people[canon] = w
        return people

    # món nào chia cho ai, mỗi người mấy phần: {chỉ số món: {người: số phần}}
    chosen: dict[int, dict[str, int]] = {}
    for a in plan.assignments:
        if not 0 <= a.index < len(receipt.items):
            warnings.append(f"Bỏ qua món số {a.index}: không có trong hóa đơn")
            continue
        people = resolve(a.participants, a.weights, receipt.items[a.index].name)
        if people:
            chosen[a.index] = people
        else:
            warnings.append(f"Món '{receipt.items[a.index].name}' không xác định được người chia, chia cho cả nhóm")

    # cả một bill chia cho ai (người dùng nói "bill 1", "bill 2"; trong máy đếm từ 0)
    n_bills = len(receipt.parts)
    by_bill: dict[int, dict[str, int]] = {}
    for rule in plan.bills:
        b = rule.bill - 1
        if not 0 <= b < max(n_bills, 1) or not any(it.bill == b or (it.bill is None and b == 0) for it in receipt.items):
            warnings.append(f"Bỏ qua luật cho bill {rule.bill}: kèo không có bill này")
            continue
        people = resolve(rule.participants, rule.weights, f"bill {rule.bill}")
        if people:
            by_bill[b] = people

    rest = resolve(plan.rest, {}, "phần còn lại") if plan.rest else {}

    subtotal = {m: 0 for m in members}
    lines: dict[str, list[ShareLine]] = {m: [] for m in members}
    item_shares: list[dict[str, int]] = []  # tiền món của từng người theo từng món, để chia phí theo bill
    for i, item in enumerate(receipt.items):
        weights = chosen.get(i) or by_bill.get(item.bill if item.bill is not None else 0) or rest or everyone
        total_w = sum(weights.values())
        shares = distribute(item.total, weights) if item.total else {p: 0 for p in weights}
        item_shares.append(shares)
        for p, v in shares.items():
            subtotal[p] += v
            g = gcd(weights[p], total_w)
            lines[p].append(
                ShareLine(index=i, name=item.name, share_num=weights[p] // g, share_den=total_w // g, amount=v, bill=item.bill)
            )

    # Phí phục vụ + VAT và giảm giá: chia theo tỷ lệ tiền món của từng người (tắt extras_by_share thì chia đều).
    # Kèo nhiều bill: phí của bill nào chỉ chia cho người có món trong bill đó.
    if n_bills and all(it.bill is not None and 0 <= it.bill < n_bills for it in receipt.items):
        groups = [(p.vat + p.service_fee, p.discount, [s for it, s in zip(receipt.items, item_shares) if it.bill == b])
                  for b, p in enumerate(receipt.parts)]
    else:
        groups = [(receipt.vat + receipt.service_fee, receipt.discount, item_shares)]
    fees = {m: 0 for m in members}
    discount = {m: 0 for m in members}
    for fee_amount, discount_amount, shares_list in groups:
        base = {m: 0 for m in members}
        for shares in shares_list:
            for p, v in shares.items():
                base[p] += v
        if not extras_by_share:
            eaters = {p for shares in shares_list for p, v in shares.items() if v > 0}
            weights = {m: 1 for m in (eaters or members)}
        else:
            weights = base if any(v > 0 for v in base.values()) else everyone
        if fee_amount:
            for p, v in distribute(fee_amount, weights).items():
                fees[p] += v
        if discount_amount:
            for p, v in distribute(discount_amount, weights).items():
                discount[p] += v

    per_person = {m: subtotal[m] + fees[m] - discount[m] for m in members}
    exact = dict(per_person)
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
        m: PersonDetail(
            subtotal=subtotal[m], extras=per_person[m] - subtotal[m], fees=fees[m], discount=discount[m],
            rounding=per_person[m] - exact[m], lines=lines[m],
        )
        for m in members
    }
    return SplitResult(per_person=per_person, total=total, warnings=warnings, details=details)
