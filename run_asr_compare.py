"""So sánh các model giọng nói trên cùng bộ file âm thanh có câu đúng (đáp án).

    python run_asr_compare.py                                  # data/voice/answers.json
    python run_asr_compare.py my_voice/answers.json            # bộ ghi âm của nhóm (cùng định dạng)
    ELEVEN_MODELS=scribe_v2,scribe_v3 python run_asr_compare.py

Định dạng answers.json: {"ten_file_khong_duoi": {"bill": "bill_01_lau", "text": "câu đúng", "people": [...],
"expected": {"An": 274590, ...}}}; file âm thanh <ten>.mp3/.m4a/.webm/.wav nằm cùng thư mục.
"bill" trỏ tới data/bills/answers.json để tính tiền mà không cần đọc ảnh.

Chỉ số:
- WER: tỉ lệ từ sai so với câu đúng (càng thấp càng tốt); "WER bỏ dấu" bỏ qua sai dấu.
- Tên đúng: tên người trong câu đúng có xuất hiện đúng trong chữ model nghe ra không.
- Chia đúng: đưa chữ nghe được qua AI hiểu câu chia + tính tiền, số tiền có khớp đáp án không (điều quan trọng nhất).
Cần ELEVENLABS_API_KEY cho ElevenLabs và LLM_API_KEY cho Grok STT, model hiểu câu chia.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from src import config, llm
from src.calc import compute_split, norm
from src.rules import check_plan
from src.schemas import Item, Receipt

AUDIO_EXT = (".mp3", ".m4a", ".webm", ".wav", ".ogg", ".mp4")


def words(s: str, accents: bool = True) -> list[str]:
    s = s.lower() if accents else norm(s)
    return re.sub(r"[^\w\s]", " ", s).split()


def wer(ref: str, hyp: str, accents: bool = True) -> float:
    r, h = words(ref, accents), words(hyp, accents)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(1, len(r))


def names_ok(ref: str, hyp: str, people: list[str]) -> tuple[int, int]:
    """(số tên nghe đúng, số tên có trong câu đúng). So có dấu: "ăn" không được tính là "An"."""
    pat = lambda n: re.compile(rf"(?<!\w){re.escape(n.lower())}(?!\w)")  # noqa: E731
    want = [n for n in people if pat(n).search(ref.lower())]
    return sum(1 for n in want if pat(n).search(hyp.lower())), len(want)


def receipt_of(bill: dict) -> Receipt:
    items = [Item(name=it["name"], qty=it["qty"], total=it["qty"] * it["price"]) for it in bill["items"]]
    return Receipt(items=items, vat=bill.get("vat", 0), service_fee=bill.get("service_fee", 0),
                   discount=bill.get("discount", 0), total=bill.get("total"))


def engines() -> list[tuple[str, dict]]:
    out = []
    if config.API_KEY and config.ASR_MODEL:
        out.append((f"cũ: {config.ASR_MODEL}", {"provider": "openai"}))
    if config.ELEVENLABS_API_KEY:
        for m in (os.getenv("ELEVEN_MODELS") or config.ELEVENLABS_MODEL).split(","):
            out.append((f"elevenlabs/{m.strip()} + gợi ý tên", {"provider": "elevenlabs", "model": m.strip(), "terms": True}))
            out.append((f"elevenlabs/{m.strip()} không gợi ý", {"provider": "elevenlabs", "model": m.strip(), "terms": False}))
    return out


def run(engine: dict, path: Path, people: list[str], receipt: Receipt) -> str:
    if engine["provider"] == "openai":
        return llm.transcribe(str(path), people, provider="openai")
    config.ELEVENLABS_MODEL, config.ELEVENLABS_KEYTERMS = engine["model"], engine["terms"]
    return llm.transcribe(str(path), people, terms=[it.name for it in receipt.items], provider="elevenlabs")


def main(answers_path: str = "data/voice/answers.json") -> None:
    answers = json.load(open(answers_path, encoding="utf-8"))
    bills = json.load(open("data/bills/answers.json", encoding="utf-8"))
    folder = Path(answers_path).parent
    todo = engines()
    if not todo:
        sys.exit("Chưa có key: điền ELEVENLABS_API_KEY và/hoặc LLM_API_KEY + ASR_MODEL trong .env")
    if not config.ELEVENLABS_API_KEY:
        print("! Chưa có ELEVENLABS_API_KEY nên chỉ chạy model cũ.\n")
    keep = (config.ELEVENLABS_MODEL, config.ELEVENLABS_KEYTERMS)
    score = {name: {"wer": [], "wer0": [], "names": [0, 0], "split": 0, "n": 0, "ms": []} for name, _ in todo}
    for key, a in answers.items():
        path = next((folder / f"{key}{e}" for e in AUDIO_EXT if (folder / f"{key}{e}").exists()), None)
        if not path:
            print(f"! thiếu file âm thanh cho {key}")
            continue
        receipt = receipt_of(bills[a["bill"]])
        print(f"\n== {key}\n   đúng: {a['text']}")
        for name, eng in todo:
            s = score[name]
            t0 = time.time()
            try:
                hyp = run(eng, path, a["people"], receipt)
            except Exception as e:  # noqa: BLE001
                print(f"   [{name}] LỖI: {e}")
                continue
            s["ms"].append(time.time() - t0)
            s["n"] += 1
            s["wer"].append(wer(a["text"], hyp))
            s["wer0"].append(wer(a["text"], hyp, accents=False))
            got, total = names_ok(a["text"], hyp, a["people"])
            s["names"][0] += got
            s["names"][1] += total
            verdict = ""
            if "expected" in a and config.PARSE_MODEL:
                try:
                    plan = llm.parse_split(hyp, receipt, a["people"])
                    plan = check_plan(plan, hyp, receipt, a["people"])
                    ok = not plan.questions and compute_split(receipt, plan, a["people"]).per_person == a["expected"]
                    s["split"] += ok
                    verdict = " | chia ĐÚNG" if ok else (" | HỎI LẠI" if plan.questions else " | chia SAI")
                except Exception as e:  # noqa: BLE001
                    verdict = f" | lỗi chia: {e}"
            print(f"   [{name}] WER {s['wer'][-1]:.0%}, tên {got}/{total}{verdict}\n      {hyp}")
    config.ELEVENLABS_MODEL, config.ELEVENLABS_KEYTERMS = keep

    print("\n" + "=" * 92)
    print(f"{'Model':42} {'WER':>6} {'bỏ dấu':>7} {'tên đúng':>9} {'chia đúng':>10} {'giây/ca':>8}")
    for name, s in score.items():
        if not s["n"]:
            continue
        avg = lambda xs: sum(xs) / len(xs)  # noqa: E731
        print(f"{name:42} {avg(s['wer']):>6.1%} {avg(s['wer0']):>7.1%} {s['names'][0]:>4}/{s['names'][1]:<4} "
              f"{s['split']:>5}/{s['n']:<4} {avg(s['ms']):>8.1f}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
