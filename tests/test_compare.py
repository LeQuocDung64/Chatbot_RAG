# Bước 6.4: test bảng so sánh bằng file kết quả giả (không đọc eval/results thật, trừ 1 test kiểm 4 file A-D có thật)
from eval.compare import DEFAULT_ROWS, RESULTS_DIR, cell, describe, load, problems, table


# 1 lần chấm giả: config tối thiểu + điểm nhóm TẤT CẢ
def snap(mode="full", sha="abc", good=54, p50=1362, **cfg):
    m = {"good": good, "total": 69, "rate": good / 69}
    return {"config": {"mode": mode, "testset_sha256": sha, **cfg},
            "scores": {"TẤT CẢ": {"Hit@1": m, "Hit@5": m, "Mức phạt": m, "Trích dẫn": m,
                                  "Từ chối": {"good": 66, "total": 79, "rate": 66 / 79}, "p50_ms": p50}}}


# Ô số: tỉ lệ + đúng/tổng; thời gian đổi ms -> giây; nhóm rỗng thì "–"
def test_cell_formats():
    s = snap()["scores"]["TẤT CẢ"]
    assert cell(s, "Answer acc") == "78.3% (54/69)" and cell(s, "Refusal acc") == "83.5% (66/79)"
    assert cell(s, "Latency p50") == "1.4 s"
    empty = {**s, "Mức phạt": {"good": 0, "total": 0, "rate": None}, "p50_ms": None}
    assert cell(empty, "Answer acc") == "–" and cell(empty, "Latency p50") == "–"


# File lưu trước 6.1 / 6.2 không có chunking / retrieval -> hiểu là char / semantic
def test_describe_old_and_new_configs():
    assert describe({}) == "char semantic"
    assert describe({"chunking": "khoan", "retrieval": "hybrid", "rerank_model": "m"}) == "khoan hybrid + rerank"


# Không so được: khác bộ câu hỏi, hoặc có bản chỉ tìm kiếm
def test_problems_catch_mismatch():
    assert problems({"A": snap(), "B": snap()}) == []
    assert "khác bộ câu hỏi" in problems({"A": snap(), "B": snap(sha="xyz")})[0]
    assert "chỉ tìm kiếm" in problems({"A": snap(), "B": snap(mode="retrieval_only")})[0]


# Bảng markdown: 1 dòng tiêu đề + 1 dòng kẻ + 1 dòng mỗi cấu hình, đúng thứ tự
def test_table_rows_in_order():
    lines = table({"A": snap(good=41), "D": snap(p50=13975)}).split("\n")
    assert len(lines) == 4 and lines[2].startswith("| A | 59.4% (41/69)") and lines[3].endswith("| 14.0 s |")


# 4 file A-D trong eval/results có thật, cùng bộ câu hỏi, đều là bản chấm đầy đủ
def test_default_rows_comparable():
    snaps = {label: load(RESULTS_DIR / name) for label, name in DEFAULT_ROWS.items()}
    assert problems(snaps) == []
