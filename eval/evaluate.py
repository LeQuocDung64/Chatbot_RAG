# Bước 5.2: chấm chatbot trên eval/testset.jsonl bằng 4 thước đo: Hit@k, mức phạt, trích dẫn, từ chối.
# Chạy:  python -X utf8 -m eval.evaluate --retrieval-only     (chỉ tìm kiếm, không gọi Gemini, vài giây)
#        python -X utf8 -m eval.evaluate --limit 5             (gọi Gemini cho 5 câu đầu)
#        python -X utf8 -m eval.evaluate --ids q003,q041       (chỉ chấm vài câu)
import argparse
import json
import re
import sys

from src.config import ROOT_DIR
from src.rag.pipeline import MIN_SCORE, TOP_K, LLMError, ask, positions, retrieve

TESTSET_FILE = ROOT_DIR / "eval" / "testset.jsonl"
HIT_KS = (1, 3, 5)
AMOUNT_RE = re.compile(r"\d{1,3}(?:\.\d{3})+")   # 400.000, 18.000.000 (số tiền viết kiểu Việt Nam)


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


# Chấm 1 câu. answer=None: chế độ chỉ tìm kiếm (từ chối = điểm cao nhất dưới ngưỡng MIN_SCORE)
def score_row(row: dict, hits: list, answer=None, error: str = "") -> dict:
    res = {"id": row["id"], "question": row["question"], "tags": row["tags"], "in_scope": row["in_scope"],
           "rank": hit_rank(row, hits) if row["in_scope"] else None,
           "top": [f"{h.chunk_id} {h.tu} → {h.den} ({h.score:.2f})" for h in hits[:3]],
           "error": error, "answer": "", "citations": [], "fine_ok": None, "citation_ok": None}
    if error:
        res["refused"] = None
        return res
    if answer is None:
        res["refused"] = not hits or hits[0].score < MIN_SCORE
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


# Gom kết quả thành các thước đo cho 1 nhóm câu (cả bộ hoặc 1 nhãn)
def metrics(results: list[dict]) -> dict:
    done = [r for r in results if not r["error"]]
    inside = [r for r in done if r["in_scope"]]
    graded = [r for r in inside if r["fine_ok"] is not None]   # có gọi Gemini
    out = {f"Hit@{k}": ratio(sum(r["rank"] is not None and r["rank"] <= k for r in inside), len(inside))
           for k in HIT_KS}
    out["Mức phạt"] = ratio(sum(r["fine_ok"] for r in graded), len(graded))
    out["Trích dẫn"] = ratio(sum(r["citation_ok"] for r in graded), len(graded))
    out["Từ chối"] = ratio(sum(r["refusal_ok"] for r in done), len(done))
    return out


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
    args = p.parse_args()

    rows = load_testset()
    if args.ids:
        wanted = set(args.ids.split(","))
        rows = [r for r in rows if r["id"] in wanted]
    rows = rows[:args.limit] if args.limit else rows

    results = []
    for i, row in enumerate(rows, start=1):
        print(f"[{i}/{len(rows)}] {row['id']} {row['question'][:70]}", file=sys.stderr)
        if args.retrieval_only:
            results.append(score_row(row, retrieve(row["question"], max(HIT_KS))))
            continue
        try:
            a = ask(row["question"], TOP_K)
            results.append(score_row(row, a.hits, a))
        except LLMError as e:   # 1 câu lỗi không làm dừng cả lượt chấm
            results.append(score_row(row, [], error=f"{e.kind}: {e}"))

    mode = "chỉ tìm kiếm (từ chối = điểm cao nhất < MIN_SCORE)" if args.retrieval_only else "đầy đủ (gọi Gemini)"
    print(f"\nChế độ: {mode}. {len(results)} câu, {sum(bool(r['error']) for r in results)} lỗi.\n")
    table = {"TẤT CẢ": metrics(results)}
    for tag in sorted({t for r in results for t in r["tags"]}):
        table[tag] = metrics([r for r in results if tag in r["tags"]])
    print_table(table)

    wrong = [(r, failures(r)) for r in results]
    wrong = [(r, w) for r, w in wrong if w]
    print(f"\nCâu sai ({len(wrong)}):")
    for r, why in wrong:
        print(f"- {r['id']} {r['question']}  {r['tags']}")
        for w in why:
            print(f"    {w}")


if __name__ == "__main__":
    main()
