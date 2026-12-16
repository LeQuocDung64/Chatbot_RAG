# Bước 1.7: hỏi đáp luật giao thông trên terminal.
import argparse
import json
import sys
import time

from src.indexing.embedder import get_model
from src.rag.pipeline import LOAI_TEXT, MIN_SCORE, TOP_K, Answer, ask, collection


# In câu trả lời, danh sách nguồn kèm điểm và thời gian ra terminal
def show(a: Answer, show_context: bool) -> None:
    print(f"\nTrả lời:\n{a.answer}")
    if a.blocked:   # bước 2.6
        print(f"(Đã chặn câu trả lời của Gemini: trích vị trí không có trong tài liệu: {'; '.join(a.blocked)})")
    if a.unverified:
        print(f"⚠ Trích dẫn chưa kiểm chứng (không phải vị trí có trong các đoạn luật đã tìm): {'; '.join(a.unverified)}")
    if a.llm_skipped:   # bước 2.4
        print(f"(Không gọi Gemini: chunk giống nhất chỉ đạt {a.hits[0].score:.3f} < ngưỡng {MIN_SCORE})")
    if a.citations:
        print(f"\nTrích dẫn: {'; '.join(a.citations)}")
    for s in a.sources:   # bước 2.5: nguyên văn luật lấy thẳng từ văn bản
        print(f"\n── Nguyên văn {s['vi_tri']} {s['van_ban']}")
        for line in s["cau_dan"] + s["noi_dung"]:
            print(f"   {line}")
        for n in s["sua_doi"]:
            print(f"   (Ghi chú: được {LOAI_TEXT.get(n['loai'], n['loai'])} bởi {n['can_cu']})")
        for r in s["hieu_luc"]:
            print(f"   (Hiệu lực riêng: từ {r['tu_ngay'] or 'theo điều kiện'}, {r['can_cu']})")
        if s.get("chuyen_tiep"):   # bước 2.7: vị trí bị NĐ 238 sửa -> nguyên văn quy định chuyển tiếp
            t = s["chuyen_tiep"]
            print(f"   (Chuyển tiếp, {t['vi_tri']} {t['van_ban']}, hiệu lực từ {t['hieu_luc_tu']}: {' '.join(t['nguyen_van'])})")
        if o := s.get("truoc_sua_doi"):   # bước 2.7b: câu hỏi nhắc thời điểm -> in thêm bản gốc NĐ 168
            print(f"── Nguyên văn trước sửa đổi {s['vi_tri']} (Nghị định 168/2024/NĐ-CP bản gốc)")
            if o["moi"]:
                print("   (Bản gốc không có vị trí này: được bổ sung mới bởi Nghị định số 238/2026/NĐ-CP)")
            for line in o["cau_dan"] + o["lines"]:
                print(f"   {line}")
    if a.not_found:
        print(f"\n⚠ Không tra được nguyên văn cho: {'; '.join(a.not_found)}")
    print(f"\nNguồn đã đưa cho Gemini (top {len(a.hits)}, điểm cosine; ★ = Gemini đã dùng):")
    for i, h in enumerate(a.hits, 1):
        star = "★" if h.chunk_id in a.used else " "
        print(f" {star}[{i}] {h.score:.3f}  {h.chunk_id}  {h.tu} -> {h.den}")
        if show_context:
            if h.cau_dan:
                print(f"      [câu dẫn {h.cau_dan_vi_tri}] {h.cau_dan}")
            for r in h.hieu_luc:
                print(f"      [hiệu lực riêng] {r['vi_tri']} từ {r['tu_ngay'] or '(theo điều kiện)'} ({r['can_cu']})")
            print("      " + h.text.replace("\n", "\n      "))
    t = a.timings
    print(f"\n(tìm kiếm {t['retrieve_ms']} ms | Gemini {t['llm_ms']} ms | prompt {t['prompt_chars']} ký tự)")


# Trả lời 1 câu hỏi; lỗi Gemini (429, 503...) -> in ra chứ không dừng chương trình
def answer_one(q: str, k: int, show_context: bool, as_json: bool = False) -> None:
    try:
        a = ask(q, k)
        if as_json:   # bước 2.3: in đúng dạng JSON mà API sẽ trả
            print(json.dumps(a.to_dict(), ensure_ascii=False, indent=2))
        else:
            show(a, show_context)
    except Exception as e:
        # Lỗi hay gặp: 429 (hết quota miễn phí, đợi 1 phút), 503 (Gemini quá tải), mất mạng. Ko in key.
        print(f"\n! Lỗi khi trả lời: {type(e).__name__}: {e}")


# Đọc tham số dòng lệnh, nạp model + index, hỏi 1 câu hoặc hỏi liên tục
def main() -> None:
    p = argparse.ArgumentParser(description="Hỏi đáp xử phạt giao thông (RAG cơ bản)")
    p.add_argument("question", nargs="?", help="câu hỏi; bỏ trống để hỏi liên tục")
    p.add_argument("-k", type=int, default=TOP_K, help=f"số chunk lấy ra (mặc định {TOP_K})")
    p.add_argument("--show-context", action="store_true", help="in nội dung các chunk")
    p.add_argument("--json", action="store_true", help="in kết quả dạng JSON (answer, used, citations, timings)")
    args = p.parse_args()

    t0 = time.perf_counter()
    get_model()    # nạp bge-m3 trước (~10 s) để câu hỏi đầu không bị chậm bất thường
    collection()   # mở index Chroma trước
    print(f"Đã nạp model + index trong {time.perf_counter() - t0:.1f}s")

    if args.question:
        answer_one(args.question, args.k, args.show_context, args.json)
        return
    while True:
        try:
            q = input("\nHỏi (Enter để thoát): ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            break
        answer_one(q, args.k, args.show_context, args.json)
    sys.exit(0)


if __name__ == "__main__":
    main()
