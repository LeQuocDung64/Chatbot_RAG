# Bước 5.2-5.4: test các hàm chấm điểm, giãn nhịp và lưu kết quả của eval/evaluate.py bằng dữ liệu giả
# (không gọi Gemini, không mở index, không chờ thật: dùng đồng hồ giả).
import json
from types import SimpleNamespace

import pytest

from eval.evaluate import (RETRY_WAITS, Pacer, amounts, ask_paced, citation_ok, counts, failures, fine_ok, groups,
                           hit_rank, metrics, p50_ms, ratio, refusal_ok, run_config, save_snapshot, score_row,
                           snapshot)
from src.rag.pipeline import LLMError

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


# Bước 5.3: đồng hồ giả, sleep chỉ cộng thời gian và ghi lại số giây đã chờ
class FakeClock:
    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


# ask giả: lần lượt trả về / ném các phần tử của outcomes, mỗi lần gọi tốn `cost` giây
def fake_ask(clock, outcomes, cost=2.0):
    calls = []

    def ask_fn(question, k):
        calls.append(question)
        clock.t += cost
        out = outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out

    return ask_fn, calls


ANSWERED = SimpleNamespace(llm_skipped=False)
SKIPPED = SimpleNamespace(llm_skipped=True)     # dưới ngưỡng: không gọi Gemini


def test_pacer_spaces_calls_from_start_of_previous_call():
    clock = FakeClock()
    pacer = Pacer(10, clock.now, clock.sleep)    # 10 lượt/phút -> cách nhau 6 giây
    ask_fn, _ = fake_ask(clock, [ANSWERED, ANSWERED])
    ask_paced("q1", pacer, ask_fn)               # lần đầu: không chờ
    ask_paced("q2", pacer, ask_fn)               # Gemini đã tốn 2 s -> chỉ chờ thêm 4 s
    assert clock.sleeps == [4.0] and pacer.calls == 2 and pacer.waited == 4.0


def test_skipped_question_does_not_use_a_slot():
    clock = FakeClock()
    pacer = Pacer(10, clock.now, clock.sleep)
    ask_fn, _ = fake_ask(clock, [ANSWERED, SKIPPED, ANSWERED], cost=0.0)
    for q in ("q1", "pho", "q3"):
        ask_paced(q, pacer, ask_fn)
    assert pacer.calls == 2                       # câu phở không tính là 1 lượt gọi
    assert clock.sleeps == [6.0]                  # phở chờ 6 s vì chưa biết trước; q3 tính từ q1 (t=0), đã đủ 6 s: không chờ
    assert sum(clock.sleeps) == pacer.waited


def test_retry_after_quota_then_success():
    clock = FakeClock()
    pacer = Pacer(0, clock.now, clock.sleep)      # rpm 0: không giãn nhịp, chỉ xem phần hỏi lại
    ask_fn, calls = fake_ask(clock, [LLMError("quota", "429"), ANSWERED])
    assert ask_paced("q1", pacer, ask_fn) is ANSWERED
    assert calls == ["q1", "q1"] and clock.sleeps == [RETRY_WAITS[0]] and pacer.retries == 1 and pacer.calls == 2


def test_gives_up_after_all_retries():
    clock = FakeClock()
    pacer = Pacer(0, clock.now, clock.sleep)
    ask_fn, calls = fake_ask(clock, [LLMError("overloaded", "503")] * 3)
    with pytest.raises(LLMError, match="503"):
        ask_paced("q1", pacer, ask_fn)
    assert len(calls) == 1 + len(RETRY_WAITS) and clock.sleeps == list(RETRY_WAITS)


@pytest.mark.parametrize("kind", ["bad_output", "config"])
def test_no_retry_for_permanent_errors(kind):
    clock = FakeClock()
    pacer = Pacer(0, clock.now, clock.sleep)
    ask_fn, calls = fake_ask(clock, [LLMError(kind, "x"), ANSWERED])
    with pytest.raises(LLMError):
        ask_paced("q1", pacer, ask_fn)
    assert calls == ["q1"] and clock.sleeps == []  # hỏi lại vô ích: sai key / JSON hỏng không tự hết


# Bước 5.4: 3 câu đã chấm (đúng, từ chối nhầm, phở) + 1 câu lỗi, có thời gian xử lý
def scored():
    return [score_row(HELMET, HITS, reply(ANSWER, ["điểm h khoản 2 Điều 7"]), ms=2000),
            score_row({**HELMET, "id": "q002", "tags": ["van_noi"]}, HITS, reply(NO_INFO), ms=3000),
            score_row(PHO, HITS, reply(NO_INFO), ms=100),
            score_row(HELMET, [], error="quota: x")]


def test_counts_are_numbers_and_p50_skips_errors():
    c = counts(scored())
    assert c["Hit@3"] == (2, 2) and c["Mức phạt"] == (1, 2) and c["Từ chối"] == (2, 3)
    assert p50_ms(scored()) == 2000                       # trung vị của 2000, 3000, 100 (câu lỗi bỏ qua)
    assert metrics(scored())["p50"] == "2.0 s" and p50_ms([score_row(PHO, HITS)]) is None


def test_groups_all_and_each_tag():
    g = groups(scored())
    assert list(g) == ["TẤT CẢ", "chuan", "ngoai_pham_vi", "van_noi"] and len(g["chuan"]) == 2


def test_snapshot_has_config_scores_and_questions():
    snap = snapshot({"date": "2026-12-17"}, scored())
    assert snap["scores"]["TẤT CẢ"]["Mức phạt"] == {"good": 1, "total": 2, "rate": 0.5}
    assert snap["scores"]["ngoai_pham_vi"]["Mức phạt"] == {"good": 0, "total": 0, "rate": None}
    assert snap["scores"]["TẤT CẢ"]["p50_ms"] == 2000
    assert [q["id"] for q in snap["questions"]] == ["q001", "q002", "q070", "q001"]


def test_save_snapshot_writes_dated_json(tmp_path):
    snap = snapshot({"date": "2026-12-17"}, scored())
    path = save_snapshot(snap, "baseline_full", tmp_path)
    assert path.name == "2026-12-17_baseline_full.json"
    assert json.loads(path.read_text(encoding="utf-8")) == snap   # đọc lại ra đúng như lúc lưu
    with pytest.raises(ValueError):
        save_snapshot(snap, "../ngoai", tmp_path)                   # tên không được chứa đường dẫn


def test_run_config_records_versions():
    pacer = Pacer(10)
    cfg = run_config(True, 79, 10, pacer, 12.4)
    assert cfg["mode"] == "retrieval_only" and cfg["gemini_model"] is None and cfg["rpm"] is None
    assert cfg["questions"] == 79 and cfg["elapsed_s"] == 12 and len(cfg["testset_sha256"]) == 12
    full = run_config(False, 79, 10, pacer, 469)
    assert full["mode"] == "full" and full["gemini_model"] and full["rpm"] == 10
