# Bước 5.2: chấm chatbot trên eval/testset.jsonl bằng 4 thước đo: Hit@k, mức phạt, trích dẫn, từ chối.
# Bước 5.3: giãn nhịp gọi Gemini theo giới hạn lượt/phút của gói miễn phí + chờ lâu rồi hỏi lại khi vẫn hết lượt.
# Bước 5.4: --save TÊN ghi cấu hình + điểm số + từng câu vào eval/results/<ngày>_<TÊN>.json làm mốc so sánh.
# Bước 6.1: --chunking char|khoan chọn collection (cách cắt chunk) để chấm.
# Bước 6.2: --retrieval semantic|hybrid chọn cách tìm (theo nghĩa / lai nghĩa + BM25).
# Bước 6.3: --rerank on|off bật / tắt reranker xếp lại ứng viên.
# Bước 6.5: --expand on|off bật / tắt mở rộng truy vấn bằng từ điển từ đời thường -> từ của luật.

import argparse
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import time
from datetime import date

from src.config import EMBEDDING_MODEL, GEMINI_MODEL, ROOT_DIR
from src.indexing.build_index import CHUNKINGS, chunking, collection_name
from src.rag.hybrid import RETRIEVALS, retrieval
from src.rag.query_expand import EXPAND_MODES, expand_on
from src.rag.rerank import RERANK_MODEL, RERANK_MODES, rerank_on
from src.rag.pipeline import MIN_SCORE, TOP_K, LLMError, ask, best_score, positions, retrieve

TESTSET_FILE = ROOT_DIR / "eval" / "testset.jsonl"
RESULTS_DIR = ROOT_DIR / "eval" / "results"
HIT_KS = (1, 3, 5)
AMOUNT_RE = re.compile(r"\d{1,3}(?:\.\d{3})+")   # 400.000, 18.000.000 (số tiền viết kiểu Việt Nam)
RPM = 10                                      # lượt gọi Gemini tối đa mỗi phút (đổi bằng --rpm)
RETRY_KINDS = ("quota", "overloaded", "timeout")   # lỗi tạm thời: chờ rồi hỏi lại
RETRY_WAITS = (30, 60)                        # giây hỏi lại thứ 2, thứ 3 (SDK đã thử nhanh 2-4-8 s)


# Giãn nhịp: 2 lần gọi Gemini cách nhau ít nhất 60/rpm giây, tính từ lúc BẮT ĐẦU lần gọi trước
class Pacer:
    def __init__(self, rpm: float, clock=time.monotonic, sleep=time.sleep):
        self.gap = 60 / rpm if rpm else 0.0
        self.clock, self.sleep = clock, sleep
        self.last = None              
        self.calls = self.retries = 0
        self.waited = 0.0             # tổng giây đã chờ (giãn nhịp + chờ hỏi lại)

    # Chờ cho đủ khoảng cách với lần gọi trước
    def wait(self) -> None:
        if self.last is not None:
            self.pause(self.gap - (self.clock() - self.last))

    # Chờ s giây (bỏ qua nếu s <= 0) và cộng vào tổng thời gian chờ
    def pause(self, s: float) -> None:
        if s > 0:
            self.sleep(s)
            self.waited += s

    # Ghi nhận 1 lần gọi Gemini bắt đầu lúc start
    def mark(self, start: float) -> None:
        self.last, self.calls = start, self.calls + 1


# Hỏi 1 câu có giãn nhịp; lỗi tạm thời thì chờ RETRY_WAITS rồi hỏi lại, hết lượt thử mới ném lỗi ra
def ask_paced(question: str, pacer: Pacer, ask_fn=ask):
    for attempt, extra in enumerate((0, *RETRY_WAITS)):
        if extra:
            pacer.retries += 1
            pacer.pause(extra)
        pacer.wait()
        start = pacer.clock()
        try:
            answer = ask_fn(question, TOP_K)
        except LLMError as e:
            pacer.mark(start)
            if e.kind not in RETRY_KINDS or attempt == len(RETRY_WAITS):
                raise
            continue
        if not answer.llm_skipped:   # câu bị chặn trước Gemini (dưới ngưỡng) không tốn lượt
            pacer.mark(start)
        return answer


# Đọc testset: mỗi dòng 1 câu hỏi kèm đáp án
def load_testset(path=TESTSET_FILE) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# Vị trí cần tìm thấy / trích dẫn: điểm nếu có, không thì khoản
def target(row: dict) -> str:
    return row["expected_diem"] or row["expected_khoan"]


# Thứ hạng (1, 2, ...) của chunk đầu tiên chứa vị trí đúng; None nếu không chunk nào chứa
def hit_rank(row: dict, hits: list) -> int | None:
    goal = target(row)
    for i, h in enumerate(hits, start=1):
        if goal in h.diem or goal in h.khoan:
            return i
    return None


# "400.000" -> 400000
def amounts(text: str) -> set[int]:
    return {int(a.replace(".", "")) for a in AMOUNT_RE.findall(text)}


# Mức phạt đúng: câu trả lời có cả mức thấp và mức cao; khoản phạt cảnh cáo thì phải nói "cảnh cáo"
def fine_ok(row: dict, answer: str) -> bool:
    if row["expected_fine"] is None:
        return "cảnh cáo" in answer.lower()
    return set(row["expected_fine"]) <= amounts(answer)


# Trích dẫn đúng: một citation (kể cả cấp cha của nó) trùng vị trí cần trích
def citation_ok(row: dict, citations: list[str]) -> bool:
    return any(target(row) in positions(c) for c in citations)


# Từ chối đúng: câu ngoài phạm vi phải từ chối, câu trong phạm vi không được từ chối
def refusal_ok(row: dict, refused: bool) -> bool:
    return refused != row["in_scope"]


# Chấm 1 câu. answer=None: chế độ chỉ tìm kiếm (từ chối = điểm cao nhất dưới ngưỡng MIN_SCORE); ms: thời gian xử lý
def score_row(row: dict, hits: list, answer=None, error: str = "", ms: int | None = None) -> dict:
    res = {"id": row["id"], "question": row["question"], "tags": row["tags"], "in_scope": row["in_scope"],
           "rank": hit_rank(row, hits) if row["in_scope"] else None,
           "top": [f"{h.chunk_id} {h.tu} → {h.den} ({h.score:.2f})" for h in hits[:3]],
           "error": error, "answer": "", "citations": [], "fine_ok": None, "citation_ok": None, "ms": ms}
    if error:
        res["refused"] = None
        return res
    if answer is None:
        res["refused"] = best_score(hits) < MIN_SCORE
    else:
        res.update(refused=answer.refused, answer=answer.answer, citations=answer.citations)
        if row["in_scope"]:
            res["fine_ok"] = not answer.refused and fine_ok(row, answer.answer)
            res["citation_ok"] = not answer.refused and citation_ok(row, answer.citations)
    res["refusal_ok"] = refusal_ok(row, res["refused"])
    return res


# "57/69 (82.6%)"; không có câu nào thì "–"
def ratio(good: int, total: int) -> str:
    return f"{good}/{total} ({good / total:.1%})" if total else "–"


# Đếm (đúng, tổng) của từng thước đo cho 1 nhóm câu (cả bộ hoặc 1 nhãn); câu lỗi không tính vào mẫu số
def counts(results: list[dict]) -> dict[str, tuple[int, int]]:
    done = [r for r in results if not r["error"]]
    inside = [r for r in done if r["in_scope"]]
    graded = [r for r in inside if r["fine_ok"] is not None]   # có gọi Gemini
    out = {f"Hit@{k}": (sum(r["rank"] is not None and r["rank"] <= k for r in inside), len(inside)) for k in HIT_KS}
    out["Mức phạt"] = (sum(r["fine_ok"] for r in graded), len(graded))
    out["Trích dẫn"] = (sum(r["citation_ok"] for r in graded), len(graded))
    out["Từ chối"] = (sum(r["refusal_ok"] for r in done), len(done))
    return out


# Trung vị thời gian xử lý (ms) của các câu không lỗi; None nếu không có số đo
def p50_ms(results: list[dict]) -> int | None:
    ms = [r["ms"] for r in results if not r["error"] and r["ms"] is not None]
    return round(statistics.median(ms)) if ms else None


# Dạng chữ để in bảng: "57/69 (82.6%)" cho từng thước đo + "p50" = trung vị thời gian
def metrics(results: list[dict]) -> dict:
    out = {name: ratio(*c) for name, c in counts(results).items()}
    p50 = p50_ms(results)
    out["p50"] = "–" if p50 is None else f"{p50 / 1000:.1f} s"
    return out


# Toàn bộ + từng nhãn
def groups(results: list[dict]) -> dict[str, list[dict]]:
    out = {"TẤT CẢ": results}
    for tag in sorted({t for r in results for t in r["tags"]}):
        out[tag] = [r for r in results if tag in r["tags"]]
    return out


# Mã commit git hiện tại, thêm "+dirty" nếu còn file sửa chưa commit; không có git thì ""
def git_version() -> str:
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=ROOT_DIR, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True,
                               cwd=ROOT_DIR, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""
    return head + ("+dirty" if dirty else "")


# Cấu hình lúc chạy: để biết con số đo trên phiên bản nào (model, chunk, ngưỡng, bộ câu hỏi, commit)
def run_config(retrieval_only: bool, n: int, rpm: float, pacer, elapsed_s: float) -> dict:
    return {"date": date.today().isoformat(), "mode": "retrieval_only" if retrieval_only else "full",
            "gemini_model": None if retrieval_only else GEMINI_MODEL, "embedding_model": EMBEDDING_MODEL,
            "chunking": chunking(), "collection": collection_name(), "retrieval": retrieval(),
            "rerank_model": RERANK_MODEL if rerank_on() else None, "expand": expand_on(),
            "chunk_size": CHUNKINGS[chunking()]["chunk_size"], "chunk_overlap": CHUNKINGS[chunking()]["chunk_overlap"],
            "top_k": TOP_K, "min_score": MIN_SCORE, "questions": n,
            "testset_sha256": hashlib.sha256(TESTSET_FILE.read_bytes()).hexdigest()[:12],
            "git": git_version(), "rpm": None if retrieval_only else rpm,
            "gemini_calls": pacer.calls, "retries": pacer.retries, "elapsed_s": round(elapsed_s)}


# Ảnh chụp kết quả để lưu: cấu hình + điểm số dạng số (đúng, tổng, tỉ lệ) theo nhóm + kết quả từng câu
def snapshot(config: dict, results: list[dict]) -> dict:
    scores = {}
    for name, rs in groups(results).items():
        scores[name] = {m: {"good": g, "total": t, "rate": round(g / t, 4) if t else None}
                        for m, (g, t) in counts(rs).items()}
        scores[name]["p50_ms"] = p50_ms(rs)
    return {"config": config, "scores": scores, "questions": results}


# Ghi ảnh chụp vào eval/results/<ngày>_<tên>.json, trả về đường dẫn
def save_snapshot(snap: dict, name: str, folder=RESULTS_DIR):
    if not re.fullmatch(r"[\w-]+", name):
        raise ValueError(f"Tên '{name}' chỉ được gồm chữ, số, '_' và '-'")
    path = folder / f"{snap['config']['date']}_{name}.json"
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


# Lý do sai của 1 câu, để in danh sách câu sai
def failures(r: dict) -> list[str]:
    if r["error"]:
        return [f"lỗi Gemini: {r['error']}"]
    why = []
    if r["in_scope"] and r["rank"] is None:
        why.append("không tìm thấy vị trí đúng trong top-k; top: " + " | ".join(r["top"]))
    if not r["refusal_ok"]:
        why.append("từ chối nhầm" if r["in_scope"] else "không từ chối câu ngoài phạm vi")
    elif r["fine_ok"] is False:
        why.append("sai mức phạt: " + r["answer"][:160])
    if r["citation_ok"] is False and r["refusal_ok"]:
        why.append(f"sai trích dẫn: {r['citations']}")
    return why


# In bảng: dòng = nhóm câu, cột = thước đo
def print_table(rows: dict[str, dict]) -> None:
    cols = list(next(iter(rows.values())))
    print(f"{'':16}" + "".join(f"{c:>17}" for c in cols))
    for name, m in rows.items():
        print(f"{name:16}" + "".join(f"{m[c]:>17}" for c in cols))


def main() -> None:
    p = argparse.ArgumentParser(description="Chấm chatbot trên eval/testset.jsonl")
    p.add_argument("--retrieval-only", action="store_true", help="chỉ đo tìm kiếm, không gọi Gemini")
    p.add_argument("--limit", type=int, help="chỉ chấm N câu đầu")
    p.add_argument("--ids", help="chỉ chấm các câu này, ví dụ q003,q041")
    p.add_argument("--rpm", type=float, default=RPM, help=f"lượt gọi Gemini tối đa mỗi phút (mặc định {RPM})")
    p.add_argument("--save", metavar="TÊN", help="lưu kết quả vào eval/results/<ngày>_<TÊN>.json")
    p.add_argument("--chunking", choices=list(CHUNKINGS), help="cách cắt chunk / collection (mặc định: biến CHUNKING)")
    p.add_argument("--retrieval", choices=list(RETRIEVALS), help="cách tìm chunk (mặc định: biến RETRIEVAL)")
    p.add_argument("--rerank", choices=list(RERANK_MODES), help="bật / tắt reranker (mặc định: biến RERANK)")
    p.add_argument("--expand", choices=list(EXPAND_MODES), help="bật / tắt mở rộng truy vấn (mặc định: biến EXPAND)")
    args = p.parse_args()
    if args.chunking:
        os.environ["CHUNKING"] = args.chunking   # đặt trước lần retrieve đầu tiên (collection mở lười)
    if args.retrieval:
        os.environ["RETRIEVAL"] = args.retrieval
    if args.rerank:
        os.environ["RERANK"] = args.rerank
    if args.expand:
        os.environ["EXPAND"] = args.expand

    rows = load_testset()
    if args.ids:
        wanted = set(args.ids.split(","))
        rows = [r for r in rows if r["id"] in wanted]
    rows = rows[:args.limit] if args.limit else rows

    retrieve("khởi động", 1)   # nạp bge-m3 + Chroma trước, để câu đầu không bị tính thêm ~10 s thời gian nạp model
    results, pacer, t0 = [], Pacer(args.rpm), time.monotonic()
    for i, row in enumerate(rows, start=1):
        print(f"[{i}/{len(rows)}] {row['id']} {row['question'][:70]}", file=sys.stderr)
        if args.retrieval_only:
            start = time.perf_counter()
            hits = retrieve(row["question"], max(HIT_KS))
            results.append(score_row(row, hits, ms=round((time.perf_counter() - start) * 1000)))
            continue
        try:
            a = ask_paced(row["question"], pacer)
            results.append(score_row(row, a.hits, a, ms=a.timings["retrieve_ms"] + a.timings["llm_ms"]))
        except LLMError as e:
            if e.kind == "config":   # sai key / tên model: câu nào cũng sẽ lỗi -> dừng luôn
                sys.exit(f"Dừng: {e}")
            results.append(score_row(row, [], error=f"{e.kind}: {e}"))   # 1 câu lỗi không làm dừng cả lượt chấm

    elapsed = time.monotonic() - t0
    mode = "chỉ tìm kiếm (từ chối = điểm cao nhất < MIN_SCORE)" if args.retrieval_only else "đầy đủ (gọi Gemini)"
    print(f"\nChế độ: {mode}. {len(results)} câu, {sum(bool(r['error']) for r in results)} lỗi.")
    if not args.retrieval_only:
        print(f"Gemini: {pacer.calls} lượt gọi, {pacer.retries} lần hỏi lại, chờ {pacer.waited:.0f} s "
              f"(tối đa {args.rpm:g} lượt/phút). Tổng thời gian: {elapsed:.0f} s.")
    print()
    print_table({name: metrics(rs) for name, rs in groups(results).items()})

    wrong = [(r, failures(r)) for r in results]
    wrong = [(r, w) for r, w in wrong if w]
    print(f"\nCâu sai ({len(wrong)}):")
    for r, why in wrong:
        print(f"- {r['id']} {r['question']}  {r['tags']}")
        for w in why:
            print(f"    {w}")

    if args.save:
        snap = snapshot(run_config(args.retrieval_only, len(results), args.rpm, pacer, elapsed), results)
        print(f"\nĐã lưu: {save_snapshot(snap, args.save).relative_to(ROOT_DIR)}")


if __name__ == "__main__":
    main()
