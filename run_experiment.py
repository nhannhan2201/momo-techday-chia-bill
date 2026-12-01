"""Chạy thử một ca: ảnh hóa đơn + (giọng nói hoặc câu chữ) + danh sách thành viên.

Ví dụ:
  python run_experiment.py --image samples/bill1.jpg --members Nam,Khanh,Nhân \
      --text "Nam không uống bia, còn lại chia đều"
  python run_experiment.py --image samples/bill1.jpg --members Nam,Khanh,Nhân --audio samples/c1.m4a
"""
import argparse
import time

from src.pipeline import run_case


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--members", required=True, help="cách nhau bởi dấu phẩy")
    ap.add_argument("--text")
    ap.add_argument("--audio")
    args = ap.parse_args()

    members = [m.strip() for m in args.members.split(",")]
    t0 = time.time()
    out = run_case(args.image, members, text=args.text, audio=args.audio)
    secs = time.time() - t0

    print("\n== Hóa đơn đọc được ==")
    for i, it in enumerate(out["receipt"].items):
        print(f"  [{i}] {it.name} x{it.qty}: {it.total:,}đ")
    r = out["receipt"]
    print(f"  VAT {r.vat:,} | phí phục vụ {r.service_fee:,} | giảm {r.discount:,} | tổng in trên bill: {r.total}")

    print(f"\n== Câu chia ==\n  {out['utterance']}")
    print("\n== AI hiểu ==")
    for a in out["plan"].assignments:
        print(f"  món [{a.index}] chia cho: {', '.join(a.participants)}")
    if not out["plan"].assignments:
        print("  chia đều tất cả")
    for q in out["plan"].questions:
        print(f"  ? {q}")

    print("\n== Mỗi người trả ==")
    for name, amount in out["result"].per_person.items():
        print(f"  {name}: {amount:,}đ")
    print(f"  Tổng: {out['result'].total:,}đ")
    for w in out["result"].warnings:
        print(f"  ! {w}")
    print(f"\nThời gian: {secs:.1f}s | log: logs/tool_calls.jsonl")


if __name__ == "__main__":
    main()
