"""Chạy hàng loạt các ca trong một file JSON và so với kết quả mong đợi (nếu có).

Mỗi ca: {"name","image","members":[...],"text"|"audio","expected":{"Nam":153333,...}}
Ca nào Model 2 đặt câu hỏi thì tính là [HỎI LẠI]: trong sản phẩm app sẽ dừng và hỏi người dùng.
"""
import json
import sys
import time

from src.pipeline import run_case


def main(path: str = "data/cases_text.json") -> None:
    cases = json.load(open(path, encoding="utf-8"))
    passed = wrong = asked = failed_run = 0
    for c in cases:
        t0 = time.time()
        try:
            out = run_case(c["image"], c["members"], text=c.get("text"), audio=c.get("audio"))
        except Exception as e:  # noqa: BLE001
            failed_run += 1
            print(f"[LỖI] {c['name']}: {e}")
            continue
        got = out["result"].per_person
        line = f"{c['name']}: {got} ({time.time() - t0:.1f}s)"
        if out["questions"]:
            asked += 1
            line = "[HỎI LẠI] " + line + "".join(f"\n    ? {q}" for q in out["questions"])
        elif "expected" in c:
            ok = got == c["expected"]
            passed += ok
            wrong += not ok
            line = ("[ĐÚNG] " if ok else "[SAI] ") + line
            if not ok:
                line += f"\n    câu AI nhận: {out['utterance']}\n    mong đợi: {c['expected']}"
        for w in out["result"].warnings:
            line += f"\n    ! {w}"
        print(line)
    print(f"\nĐúng {passed} | sai {wrong} | hỏi lại {asked} | lỗi chạy {failed_run} (tổng {len(cases)} ca).")


if __name__ == "__main__":
    main(*sys.argv[1:2])
