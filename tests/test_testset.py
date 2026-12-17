# Bước 5.1: kiểm tra bộ câu hỏi đánh giá eval/testset.jsonl (đủ câu, đủ loại, đáp án đúng với bảng luật).
import json

import pytest

from scripts.build_testset import LAW_TEXT_FILE, LAW_TEXT_OLD_FILE, SEED_FILE, TESTSET_FILE, build_row, read_jsonl

ROWS = read_jsonl(TESTSET_FILE)
IN_SCOPE = [r for r in ROWS if r["in_scope"]]

FAKE_LAW = {
    "khoản 2 Điều 7": {"lines": ["2. Phạt tiền từ 400.000 đồng đến 600.000 đồng đối với người điều khiển xe ..."]},
    "điểm h khoản 2 Điều 7": {"lines": ["h) Không đội “mũ bảo hiểm cho người đi mô tô, xe máy” ..."]},
    "khoản 1a Điều 6": {"lines": ["1a. Phạt cảnh cáo đối với người điều khiển xe ô tô ..."]},
}
FAKE_OLD = {"điểm m khoản 3 Điều 6": {"lines": ["m) ..."], "moi": False,
                                       "cau_dan": ["3. Phạt tiền từ 800.000 đồng đến 1.000.000 đồng đối với ..."]}}


def test_size_and_out_of_scope_ratio():
    assert 50 <= len(ROWS) <= 100
    assert 0.10 <= 1 - len(IN_SCOPE) / len(ROWS) <= 0.15   # ~10–15% câu ngoài phạm vi


def test_ids_and_questions_unique():
    assert len({r["id"] for r in ROWS}) == len(ROWS)
    assert len({r["question"] for r in ROWS}) == len(ROWS)


# Đủ các kiểu diễn đạt và các nhóm câu khó theo ROADMAP 5.1
@pytest.mark.parametrize("tag, at_least", [("van_noi", 5), ("viet_tat", 3), ("gian_tiep", 5), ("khong_dau", 2),
                                           ("nd238", 5), ("thoi_diem", 1), ("canh_cao", 1), ("de_danh", 3)])
def test_has_question_kinds(tag, at_least):
    assert sum(tag in r["tags"] for r in ROWS) >= at_least


# Điều chứa khoản, khoản chứa điểm; câu ngoài phạm vi không có đáp án
def test_expected_fields_consistent():
    for r in ROWS:
        fields = [r["expected_dieu"], r["expected_khoan"], r["expected_diem"], r["expected_fine"]]
        if not r["in_scope"]:
            assert fields == [None] * 4 and "ngoai_pham_vi" in r["tags"], r["id"]
            continue
        assert r["expected_khoan"].endswith(r["expected_dieu"]), r["id"]
        assert r["expected_diem"] is None or r["expected_diem"].endswith(r["expected_khoan"]), r["id"]
        fine = r["expected_fine"]
        assert fine is None or 0 < fine[0] < fine[1], r["id"]


# testset.jsonl phải đúng bằng kết quả chạy lại script trên seed + bảng luật thật (không ai sửa tay)
@pytest.mark.skipif(not LAW_TEXT_FILE.exists(), reason="chưa build index (vectorstore/law_text.json)")
def test_testset_matches_law_tables():
    law = json.loads(LAW_TEXT_FILE.read_text(encoding="utf-8"))
    law_old = json.loads(LAW_TEXT_OLD_FILE.read_text(encoding="utf-8"))
    rebuilt = [build_row(i, s, law, law_old) for i, s in enumerate(read_jsonl(SEED_FILE), start=1)]
    assert rebuilt == ROWS


def test_build_row_reads_fine_from_lead_line():
    row = build_row(1, {"question": "q", "position": "điểm h khoản 2 Điều 7", "tags": ["chuan"]}, FAKE_LAW, FAKE_OLD)
    assert (row["expected_dieu"], row["expected_khoan"], row["expected_diem"]) == \
        ("Điều 7", "khoản 2 Điều 7", "điểm h khoản 2 Điều 7")
    assert row["expected_fine"] == [400000, 600000] and row["as_of"] == "current"


def test_build_row_warning_and_old_text():
    warn = build_row(2, {"question": "q", "position": "khoản 1a Điều 6", "tags": ["canh_cao"]}, FAKE_LAW, FAKE_OLD)
    assert warn["expected_fine"] is None and warn["expected_diem"] is None
    old = build_row(3, {"question": "q", "position": "điểm m khoản 3 Điều 6", "old": True, "tags": ["thoi_diem"]},
                    FAKE_LAW, FAKE_OLD)
    assert old["expected_fine"] == [800000, 1000000] and old["as_of"] == "old"   # mức phạt lấy từ bản gốc


@pytest.mark.parametrize("seed, error", [
    ({"question": "q", "position": "điểm z khoản 2 Điều 7", "tags": ["chuan"]}, "không có vị trí"),
    ({"question": "q", "position": "điểm h khoản 2 Điều 7", "tags": ["la"]}, "nhãn lạ"),
    ({"question": "q", "position": "điểm h khoản 2 Điều 7", "tags": ["canh_cao"]}, "canh_cao"),   # có tiền phạt
    ({"question": "q", "position": "khoản 1a Điều 6", "tags": ["chuan"]}, "canh_cao"),           # thiếu nhãn
], ids=["bad-position", "bad-tag", "fine-tagged-warning", "warning-untagged"])
def test_build_row_rejects_bad_seed(seed, error):
    with pytest.raises(ValueError, match=error):
        build_row(1, seed, FAKE_LAW, FAKE_OLD)
