# Bước 5.2: test các hàm chấm điểm của eval/evaluate.py bằng dữ liệu giả (không gọi Gemini, không mở index).
from types import SimpleNamespace

import pytest

from eval.evaluate import (amounts, citation_ok, failures, fine_ok, hit_rank, metrics, ratio, refusal_ok,
                           score_row)

HELMET = {"id": "q001", "question": "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?", "in_scope": True,
          "expected_dieu": "Điều 7", "expected_khoan": "khoản 2 Điều 7", "expected_diem": "điểm h khoản 2 Điều 7",
          "expected_fine": [400000, 600000], "as_of": "current", "tags": ["chuan"]}
WARNING = {**HELMET, "id": "q041", "expected_khoan": "khoản 1a Điều 6", "expected_diem": None, "expected_fine": None,
           "tags": ["nd238", "canh_cao"]}
PHO = {"id": "q070", "question": "Cách nấu phở bò ngon", "in_scope": False, "expected_dieu": None,
       "expected_khoan": None, "expected_diem": None, "expected_fine": None, "as_of": "current",
       "tags": ["ngoai_pham_vi"]}
ANSWER = "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP)."
NO_INFO = "Không có thông tin trong văn bản được cung cấp."


# Chunk giả: chỉ cần các trường evaluate đọc
def hit(cid, diem=(), khoan=(), score=0.7):
    return SimpleNamespace(chunk_id=cid, diem=list(diem), khoan=list(khoan), score=score, tu="?", den="?")


# Câu trả lời giả của pipeline.ask
def reply(text, citations=()):
    return SimpleNamespace(answer=text, citations=list(citations), refused=text == NO_INFO)


HITS = [hit("c0030", diem=["điểm k khoản 3 Điều 6"], khoan=["khoản 3 Điều 6"]),
        hit("c0051", diem=["điểm h khoản 2 Điều 7", "điểm i khoản 2 Điều 7"], khoan=["khoản 2 Điều 7"]),
        hit("c0009", khoan=["khoản 1a Điều 6"])]


def test_hit_rank_finds_point_or_clause():
    assert hit_rank(HELMET, HITS) == 2
    assert hit_rank(WARNING, HITS) == 3                       # khoản không có điểm: tìm trong danh sách khoản
    assert hit_rank({**HELMET, "expected_diem": "điểm z khoản 2 Điều 7"}, HITS) is None


def test_amounts_reads_vietnamese_money():
    assert amounts("từ 18.000.000 đồng đến 20.000.000 đồng, khoản 9") == {18000000, 20000000}
    assert amounts("quá 15 km/h, 0,25 miligam") == set()      # số nhỏ / số thập phân không phải tiền


@pytest.mark.parametrize("row, text, ok", [
    (HELMET, ANSWER, True),
    (HELMET, "Phạt tiền từ 400.000 đồng đến 800.000 đồng.", False),    # sai mức cao
    (HELMET, "Phạt tiền 600.000 đồng.", False),                         # thiếu mức thấp
    (WARNING, "Người lái bị phạt cảnh cáo (khoản 1a Điều 6).", True),
    (WARNING, "Phạt tiền từ 800.000 đồng đến 1.000.000 đồng.", False),  # trả lời theo luật cũ
], ids=["helmet-ok", "wrong-max", "missing-min", "warning-ok", "warning-old-law"])
def test_fine_ok(row, text, ok):
    assert fine_ok(row, text) is ok


def test_citation_ok_needs_exact_point():
    assert citation_ok(HELMET, ["điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP"])
    assert not citation_ok(HELMET, ["điểm i khoản 2 Điều 7"])       # cùng khoản, sai điểm
    assert not citation_ok(HELMET, ["khoản 2 Điều 7"])              # chỉ trích khoản là chưa đủ
    assert citation_ok(WARNING, ["khoản 1a Điều 6"])


def test_refusal_ok():
    assert refusal_ok(PHO, True) and not refusal_ok(PHO, False)
    assert refusal_ok(HELMET, False) and not refusal_ok(HELMET, True)


def test_score_row_full_mode():
    good = score_row(HELMET, HITS, reply(ANSWER, ["điểm h khoản 2 Điều 7"]))
    assert (good["rank"], good["fine_ok"], good["citation_ok"], good["refusal_ok"]) == (2, True, True, True)
    assert failures(good) == []
    refused = score_row(HELMET, HITS, reply(NO_INFO))                 # từ chối nhầm: mức phạt, trích dẫn đều sai
    assert (refused["fine_ok"], refused["citation_ok"], refused["refusal_ok"]) == (False, False, False)
    assert failures(refused) == ["từ chối nhầm"]
    pho = score_row(PHO, HITS, reply(NO_INFO))
    assert pho["rank"] is None and pho["fine_ok"] is None and pho["refusal_ok"]


def test_score_row_retrieval_only_uses_threshold():
    low = [hit("c0134", score=0.45)]                                   # dưới MIN_SCORE 0.50 -> coi như từ chối
    assert score_row(PHO, low)["refusal_ok"]
    r = score_row(HELMET, low)
    assert r["refused"] and not r["refusal_ok"] and r["fine_ok"] is None
    assert failures(r)[0].startswith("không tìm thấy vị trí đúng trong top-k")


def test_score_row_error_is_not_counted():
    err = score_row(HELMET, [], error="quota: hết hạn mức")
    assert failures(err) == ["lỗi Gemini: quota: hết hạn mức"]
    ok = score_row(HELMET, HITS, reply(ANSWER, ["điểm h khoản 2 Điều 7"]))
    m = metrics([err, ok])                                             # câu lỗi không tính vào mẫu số
    assert m["Hit@1"] == "0/1 (0.0%)" and m["Hit@3"] == "1/1 (100.0%)" and m["Mức phạt"] == "1/1 (100.0%)"
    assert m["Từ chối"] == "1/1 (100.0%)"


def test_metrics_retrieval_only_has_no_answer_scores():
    m = metrics([score_row(HELMET, HITS), score_row(PHO, [hit("c0001", score=0.3)])])
    assert m["Hit@3"] == "1/1 (100.0%)" and m["Mức phạt"] == "–" and m["Từ chối"] == "2/2 (100.0%)"
    assert ratio(0, 0) == "–"
