"""Thử bước hiểu câu chia với model thật trên các ca khó (không cần ảnh, tốn rất ít tiền).

    python run_rules.py                      # samples/cases_rules.json
    python run_rules.py samples/cases_rules.json 3   # chạy mỗi ca 3 lần (model không ổn định thì sẽ lộ ra)

ĐÚNG = số tiền từng người khớp đáp án. HỎI LẠI = AI hoặc luật kiểm tra hỏi lại người dùng (an toàn, không chia sai).
SAI = ra số tiền khác đáp án mà không hỏi lại (tệ nhất).
"""
import json
import sys
import time

from src.calc import compute_split
from src.pipeline import merge_receipts, split_bill
from src.schemas import Receipt, SplitPlan


def main(path: str = "samples/cases_rules.json", repeat: str = "1") -> None:
    data = json.load(open(path, encoding="utf-8"))
    receipts = {k: Receipt(**v) for k, v in data["receipts"].items()}
    ok = wrong = asked = err = 0
    for c in data["cases"] * int(repeat):
        receipt = merge_receipts([receipts[b] for b in c["bills"]])
        want = compute_split(receipt, SplitPlan(**c["expect"]), c["members"]).per_person
        t0 = time.time()
        try:
            out = split_bill(receipt, c["text"], c["members"], payer=c.get("speaker"), round_to=1)
        except Exception as e:  # noqa: BLE001
            err += 1
            print(f"[LỖI] {c['name']}: {e}")
            continue
        got, plan = out["result"].per_person, out["plan"]
        took = f"({time.time() - t0:.1f}s)"
        if out["questions"]:
            asked += 1
            print(f"[HỎI LẠI] {c['name']} {took}\n    câu: {c['text']}" + "".join(f"\n    ? {q}" for q in out["questions"]))
        elif got == want:
            ok += 1
            print(f"[ĐÚNG] {c['name']} {took}  | AI hiểu: {plan.understanding}")
        else:
            wrong += 1
            print(f"[SAI] {c['name']} {took}\n    câu: {c['text']}\n    AI hiểu: {plan.understanding}"
                  f"\n    ra: {got}\n    đúng: {want}\n    plan: {plan.model_dump(exclude={'understanding'})}")
    print(f"\nĐúng {ok} | hỏi lại {asked} | sai {wrong} | lỗi {err}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
