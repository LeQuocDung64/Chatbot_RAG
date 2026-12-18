# Bước 6.4: đọc các file kết quả đã lưu (eval/results/*.json) và in bảng so sánh cấu hình dạng markdown.
# Số trong bảng lấy thẳng từ file, không gõ tay; các file phải cùng bộ câu hỏi (testset_sha256) và là bản chấm đầy đủ.
import argparse
import json
import sys

from src.config import ROOT_DIR

RESULTS_DIR = ROOT_DIR / "eval" / "results"

# Dòng mặc định của bảng 6.4 trong ROADMAP: nhãn -> file kết quả (chấm đầy đủ có Gemini)
DEFAULT_ROWS = {
    "A. Chunk theo ký tự + semantic": "2026-12-17_baseline_full.json",
    "B. Chunk theo Điều/Khoản + semantic": "2026-12-17_khoan_full.json",
    "C. B + Hybrid (BM25 + semantic)": "2026-12-17_hybrid_full.json",
    "D. C + Reranker": "2026-12-17_rerank_full.json",
    "E. C + Mở rộng câu hỏi (từ điển)": "2026-12-18_expand_full.json",
}
COLUMNS = ["Hit@1", "Hit@5", "Answer acc", "Citation acc", "Refusal acc", "Latency p50"]
METRIC = {"Hit@1": "Hit@1", "Hit@5": "Hit@5", "Answer acc": "Mức phạt", "Citation acc": "Trích dẫn",
          "Refusal acc": "Từ chối"}


# Đọc 1 file kết quả
def load(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# Mô tả cấu hình của 1 lần chấm; file lưu trước 6.1 / 6.2 chưa có trường -> lúc đó chỉ có char / semantic
def describe(config: dict) -> str:
    rerank = "+ rerank" if config.get("rerank_model") else ""
    expand = "+ expand" if config.get("expand") else ""   # 6.5; file trước 6.5 không có -> tắt
    return " ".join(x for x in (config.get("chunking") or "char", config.get("retrieval") or "semantic", rerank, expand)
                    if x)


# Kiểm tra các lần chấm so sánh được: cùng bộ câu hỏi, đều là bản chấm đầy đủ; trả về danh sách lỗi
def problems(snaps: dict[str, dict]) -> list[str]:
    out = []
    shas = {label: s["config"]["testset_sha256"] for label, s in snaps.items()}
    if len(set(shas.values())) > 1:
        out.append(f"khác bộ câu hỏi (testset_sha256): {shas}")
    out += [f"{label}: là bản chỉ tìm kiếm, thiếu mức phạt / trích dẫn" for label, s in snaps.items()
            if s["config"]["mode"] != "full"]
    return out


# 1 ô: "78.3% (54/69)"; thời gian: "1.4 s"
def cell(scores: dict, col: str) -> str:
    if col == "Latency p50":
        return f"{scores['p50_ms'] / 1000:.1f} s" if scores["p50_ms"] is not None else "–"
    m = scores[METRIC[col]]
    return f"{m['rate']:.1%} ({m['good']}/{m['total']})" if m["total"] else "–"


# Bảng markdown: dòng = cấu hình, cột = thước đo (nhóm TẤT CẢ)
def table(snaps: dict[str, dict]) -> str:
    lines = ["| Cấu hình | " + " | ".join(COLUMNS) + " |", "|---" * (len(COLUMNS) + 1) + "|"]
    for label, s in snaps.items():
        lines.append(f"| {label} | " + " | ".join(cell(s["scores"]["TẤT CẢ"], c) for c in COLUMNS) + " |")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description="In bảng so sánh các lần chấm đã lưu trong eval/results/")
    p.add_argument("files", nargs="*", help="tên file trong eval/results/ (mặc định: 4 dòng A-D của bước 6.4)")
    args = p.parse_args()
    rows = {f: f for f in args.files} if args.files else DEFAULT_ROWS
    snaps = {label: load(RESULTS_DIR / name) for label, name in rows.items()}
    bad = problems(snaps)
    if bad:
        sys.exit("Không so sánh được:\n  " + "\n  ".join(bad))
    s0 = next(iter(snaps.values()))["config"]
    print(f"Bộ câu hỏi {s0['testset_sha256']}, {s0['questions']} câu; Gemini {s0['gemini_model']}; "
          f"embedding {s0['embedding_model']}\n")
    for label, s in snaps.items():
        print(f"- {label}: {rows[label]} ({describe(s['config'])}, ngày {s['config']['date']})")
    print()
    print(table(snaps))


if __name__ == "__main__":
    main()
