"""Đọc lại toàn bộ ảnh bill mẫu và so với đáp án trong data/bills/answers.json.

  python run_ocr.py [số lần mỗi ảnh] [file kết quả .json] [chỉ ảnh có chữ này trong tên]

Mỗi ảnh tên <bill>_<kiểu>.jpg (ví dụ bill_01_lau_photo.jpg) được so với đáp án của <bill>.
Ảnh nào không có trên máy thì bỏ qua. Mỗi lần đọc chấm:
- món: thành tiền từng dòng khớp đáp án (không so tên)
- số lượng: khớp đáp án, kể cả số lẻ như 2,03 (kg)
- phí: VAT, phí phục vụ, giảm giá đúng
- tên sạch: không còn mã thuế (VAT08) hay mã vạch trong tên món
- tổng in: tổng khách phải trả đọc đúng
- tiền chia: tiền món + phí − giảm đúng bằng tổng khách trả (con số cả nhóm sẽ chia)
"""
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src import llm

BILLS = Path("data/bills")
_DIRTY = re.compile(r"\bVAT\s?\d|\d{8,}")  # mã thuế, mã vạch còn dính trong tên món


def expected_lines(ans: dict) -> list[tuple[int, float]]:
    return sorted((it.get("total", round(it["qty"] * it["price"])), float(it["qty"])) for it in ans["items"])


def grade(receipt, ans: dict) -> dict:
    """Ảnh quá mờ không chắc giá từng món thì đáp án để "items": null: chỉ chấm phí, tổng và tiền chia."""
    exp = expected_lines(ans) if ans.get("items") is not None else None
    got = sorted((it.total, float(it.qty)) for it in receipt.items)
    money_items = None if exp is None else [t for t, _ in got] == [t for t, _ in exp]
    qty = None if exp is None else money_items and all(abs(a[1] - b[1]) < 0.01 for a, b in zip(got, exp))
    fees = (receipt.vat == ans.get("vat", 0) and receipt.service_fee == ans.get("service_fee", 0)
            and receipt.discount == ans.get("discount", 0))
    pays = sum(it.total for it in receipt.items) + receipt.vat + receipt.service_fee - receipt.discount
    # ảnh chụp thiếu món ("partial"): đúng là không bịa cho khớp, tiền chia = đúng các món thấy được, app sẽ báo lệch tổng in
    want = sum(t for t, _ in exp) - ans.get("discount", 0) + ans.get("vat", 0) if ans.get("partial") else ans["total"]
    return {
        "món": money_items, "số lượng": qty, "phí": fees, "tên sạch": not any(_DIRTY.search(it.name) for it in receipt.items),
        "tổng in": receipt.total == ans["total"], "tiền chia": pays == want,
    }


def main(repeat: str = "3", out: str | None = None, only: str = "") -> None:
    answers = json.load(open(BILLS / "answers.json", encoding="utf-8"))
    jobs = []
    for img in sorted(BILLS.rglob("*.jpg")):  # ảnh bill thật để trong data/bills/private (không đưa lên git)
        key = next((k for k in answers if img.stem.startswith(k + "_")), None)
        if key and only in img.stem:
            jobs += [(img, key)] * int(repeat)

    def run(job):
        img, key = job
        t0 = time.time()
        try:
            r = llm.ocr_receipt(str(img))
            return img.name, grade(r, answers[key]), r.model_dump(), time.time() - t0, None
        except Exception as e:  # noqa: BLE001
            return img.name, None, None, time.time() - t0, str(e)[:200]

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(run, jobs))

    checks = ["món", "số lượng", "phí", "tên sạch", "tổng in", "tiền chia"]
    total = {c: 0 for c in checks}
    graded = {c: 0 for c in checks}
    errors = 0
    print(f"{'ảnh':34}" + "".join(f"{c:>11}" for c in checks) + "   giây")
    for name in sorted({r[0] for r in results}):
        rows = [r for r in results if r[0] == name]
        ok = [r for r in rows if r[1]]
        errors += len(rows) - len(ok)
        cells = ""
        for c in checks:
            if ok and all(r[1][c] is None for r in ok):
                cells += f"{'-':>11}"
                continue
            n = sum(bool(r[1][c]) for r in ok)
            total[c] += n
            graded[c] += len(rows)
            cells += f"{f'{n}/{len(rows)}':>11}"
        secs = max(r[3] for r in rows)
        print(f"{name:34}{cells}   {secs:5.1f}")
        for r in rows:
            if r[4]:
                print(f"    lỗi: {r[4]}")
            elif not all(v is not False for v in r[1].values()):
                rc = r[2]
                print(f"    sai {[c for c in checks if r[1][c] is False]}: vat {rc['vat']:,} phí {rc['service_fee']:,} "
                      f"giảm {rc['discount']:,} tổng {rc['total']} | qty {[it['qty'] for it in rc['items']]}")
    print(f"\nTổng {len(results)} lần đọc, lỗi chạy {errors}. " + ", ".join(f"{c} {total[c]}/{graded[c]}" for c in checks))
    if out:
        Path(out).write_text(json.dumps([{"image": r[0], "grade": r[1], "receipt": r[2], "secs": round(r[3], 1),
                                          "error": r[4]} for r in results], ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:4])
