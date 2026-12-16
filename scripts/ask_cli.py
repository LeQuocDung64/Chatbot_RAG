# Bước 1.7: hỏi đáp luật giao thông trên terminal.
import argparse
import sys
import time

from src.indexing.embedder import get_model
from src.rag.pipeline import TOP_K, Answer, ask, collection


# In câu trả lời, danh sách nguồn kèm điểm và thời gian ra terminal
def show(a: Answer, show_context: bool) -> None:
    print(f"\nTrả lời:\n{a.answer}")
    print(f"\nNguồn đã đưa cho Gemini (top {len(a.hits)}, điểm cosine):")
    for i, h in enumerate(a.hits, 1):
        print(f"  [{i}] {h.score:.3f}  {h.chunk_id}  {h.tu} -> {h.den}")
        if show_context:
            if h.cau_dan:
                print(f"      [câu dẫn {h.cau_dan_vi_tri}] {h.cau_dan}")
            for r in h.hieu_luc:
                print(f"      [hiệu lực riêng] {r['vi_tri']} từ {r['tu_ngay'] or '(theo điều kiện)'} ({r['can_cu']})")
            print("      " + h.text.replace("\n", "\n      "))
    t = a.timings
    print(f"\n(tìm kiếm {t['retrieve_ms']} ms | Gemini {t['llm_ms']} ms | prompt {t['prompt_chars']} ký tự)")


# Trả lời 1 câu hỏi; lỗi Gemini (429, 503...) -> in ra chứ không dừng chương trình
def answer_one(q: str, k: int, show_context: bool) -> None:
    try:
        show(ask(q, k), show_context)
    except Exception as e:
        # Lỗi hay gặp: 429 (hết quota miễn phí, đợi 1 phút), 503 (Gemini quá tải), mất mạng. Ko in key.
        print(f"\n! Lỗi khi trả lời: {type(e).__name__}: {e}")


# Đọc tham số dòng lệnh, nạp model + index, hỏi 1 câu hoặc hỏi liên tục
def main() -> None:
    p = argparse.ArgumentParser(description="Hỏi đáp xử phạt giao thông (RAG cơ bản)")
    p.add_argument("question", nargs="?", help="câu hỏi; bỏ trống để hỏi liên tục")
    p.add_argument("-k", type=int, default=TOP_K, help=f"số chunk lấy ra (mặc định {TOP_K})")
    p.add_argument("--show-context", action="store_true", help="in nội dung các chunk")
    args = p.parse_args()

    t0 = time.perf_counter()
    get_model()    # nạp bge-m3 trước (~10 s) để câu hỏi đầu không bị chậm bất thường
    collection()   # mở index Chroma trước
    print(f"Đã nạp model + index trong {time.perf_counter() - t0:.1f}s")

    if args.question:
        answer_one(args.question, args.k, args.show_context)
        return
    while True:
        try:
            q = input("\nHỏi (Enter để thoát): ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            break
        answer_one(q, args.k, args.show_context)
    sys.exit(0)


if __name__ == "__main__":
    main()
