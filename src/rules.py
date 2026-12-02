"""Luật cố định (không dùng AI) đặt quanh bước hiểu câu chia.

- Trước khi nghe: `asr_terms` lấy tên người, tên món để gợi ý cho model giọng nói.
- Sau khi AI hiểu: `check_plan` soát những lỗi hay gặp. Thấy nghi thì thêm câu hỏi để người dùng nói lại,
  thay vì âm thầm chia đều (chia sai mà không ai biết tệ hơn hỏi lại một lần).
"""
import re

from .calc import norm
from .schemas import Receipt, SplitPlan

# "bill 2", "bill thứ hai", "bill đầu", "bill cuối"; giọng nói hay chép "bill" thành "bin", "biu", "bil"
_BILL_WORD = r"(?:bill|bin|biu|bil|hoa don|hd)"
_ORDINAL = {
    "1": 1, "mot": 1, "nhat": 1, "dau": 1, "dau tien": 1,
    "2": 2, "hai": 2, "nhi": 2,
    "3": 3, "ba": 3,
    "4": 4, "bon": 4, "tu": 4,
    "5": 5, "nam": 5,
}
_BILL_RE = re.compile(rf"\b{_BILL_WORD}\s*(?:thu\s*|so\s*)?(dau tien|\d+|mot|nhat|dau|hai|nhi|ba|bon|tu|nam|cuoi|sau)\b")

# từ cho thấy câu nói có chia riêng (không phải "chia đều cả nhóm")
_SPECIFIC = re.compile(r"\b(tra|bao|khong|rieng|chi|tru|ngoai|gap|phan|uong|an|cua|mot minh|tu tra|het)\b")
_EQUAL_ONLY = re.compile(r"^\s*(cu |thi |la )?chia deu( het| ca| tat ca| cho ca nhom| cho moi nguoi| nhe| di| nha)*\s*[.!]?\s*$")


def bill_mentions(utterance: str, n_bills: int) -> set[int]:
    """Các bill (đếm từ 1) được nhắc trong câu. "bill cuối"/"bill sau" = bill cuối cùng."""
    text = norm(utterance)
    out = set()
    for m in _BILL_RE.finditer(text):
        word = m.group(1)
        if word in ("cuoi", "sau"):
            out.add(n_bills)
        elif word.isdigit():
            out.add(int(word))
        elif word in _ORDINAL:
            out.add(_ORDINAL[word])
    return out


def _name_in(text: str, name: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(norm(name))}(?![a-z0-9])", text) is not None


def check_plan(plan: SplitPlan, utterance: str, receipt: Receipt, members: list[str], speaker: str | None = None) -> SplitPlan:
    """Soát kết quả AI bằng luật. Trả về plan (có thể thêm câu hỏi)."""
    questions = list(plan.questions)
    n_bills = len(receipt.parts) or 1
    bill_of = [(it.bill if it.bill is not None else 0) for it in receipt.items]

    # 1. nhắc tới bill không có trong kèo
    said = bill_mentions(utterance, n_bills)
    missing = sorted(b for b in said if b > n_bills)
    if missing:
        questions.append(
            f"Kèo này chỉ có {n_bills} bill, mà câu nói nhắc tới bill {', '.join(map(str, missing))}. Bạn nói lại giúp mình nhé?"
        )

    # 2. nói "bill k" mà AI không gán gì cho bill đó (không có luật cả bill, cũng không gán món nào trong bill)
    if n_bills > 1:
        ruled = {r.bill for r in plan.bills}
        touched = {bill_of[a.index] + 1 for a in plan.assignments if 0 <= a.index < len(bill_of)}
        for b in sorted(said):
            if b <= n_bills and b not in ruled and b not in touched and not plan.rest:
                questions.append(f"Bill {b} chia cho ai vậy? Mình chưa hiểu phần này.")

    # 3. câu nói chia riêng cho người cụ thể mà AI lại ra "chia đều tất cả"
    text = norm(utterance)
    plan_empty = not plan.assignments and not plan.bills and not plan.rest
    named = [m for m in members if _name_in(text, m)]
    speaker_said = speaker is not None and re.search(r"\b(toi|minh|tao|to|tui|em|anh)\b", text)
    everyone_named = len(named) == len(members)
    if (
        plan_empty and not questions and not _EQUAL_ONLY.match(text)
        and (named or speaker_said) and not everyone_named and _SPECIFIC.search(text)
    ):
        who = ", ".join(named) if named else speaker
        questions.append(f"Mình hiểu là chia đều cho cả nhóm, nhưng câu nói có nhắc riêng tới {who}. Bạn nói rõ hơn giúp mình nhé?")

    # 4. luật nói về bill khi kèo chỉ có một bill: coi như cả hóa đơn
    if n_bills == 1 and plan.bills:
        plan = plan.model_copy(update={"bills": [r.model_copy(update={"bill": 1}) for r in plan.bills[:1]]})

    if questions != plan.questions:
        plan = plan.model_copy(update={"questions": list(dict.fromkeys(questions))})
    return plan


_BAD = re.compile(r"[<>{}\[\]\\]")


def asr_terms(members: list[str] | None, receipt: Receipt | None = None) -> list[str]:
    """Từ khóa gợi ý cho model giọng nói: tên người trước, rồi tên món."""
    return clean_terms(list(members or []) + ([it.name for it in receipt.items] if receipt else []))


def clean_terms(terms: list[str], limit: int = 60) -> list[str]:
    """Bỏ trùng, bỏ ký tự ElevenLabs không nhận, mỗi từ khóa tối đa 5 từ và 50 ký tự, thêm từ hay dùng khi chia bill."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in list(terms) + ["bill", "chia đều"]:
        t = re.sub(r"\s*\(.*$", "", str(raw))  # "Nam (@nam)", "Lan (khách)" -> "Nam", "Lan"
        t = " ".join(_BAD.sub(" ", t).split()[:5])[:50].strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:limit]
