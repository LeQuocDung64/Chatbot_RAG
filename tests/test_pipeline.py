# Bước 2.8: test ghép prompt, nhận diện thời điểm, kiểm tra trích dẫn, tra nguyên văn (không gọi Gemini, không mở index)
from datetime import date

import pytest

from src.rag import pipeline
from src.rag.pipeline import (TIME_RE, Hit, amend_warning, amended_positions, build_prompt, check_citations,
                              hieu_luc_lines, positions, source_texts)

from tests.conftest import ND238, SOURCE

NOTE_M = {"vi_tri": "điểm m khoản 3 Điều 6", "loai": "sua_doi", "can_cu": f"khoản 2 Điều 2 {ND238}"}


# Hit giả: 1 chunk của Điều 7 (hoặc chunk có điểm bị NĐ 238 sửa)
def make_hit(**kw):
    base = dict(chunk_id="c0001", score=0.7, text="h) Không đội mũ bảo hiểm;", tu="điểm g khoản 2 Điều 7",
                den="điểm h khoản 2 Điều 7", source=SOURCE, tieu_de_dieu={"7": "Xử phạt người điều khiển xe mô tô"},
                sua_doi=[], cau_dan_vi_tri="khoản 2 Điều 7", cau_dan="2. Phạt tiền từ 400.000 đồng đến 600.000 đồng:",
                khoan=["khoản 2 Điều 7"], diem=["điểm g khoản 2 Điều 7", "điểm h khoản 2 Điều 7"])
    base.update(kw)
    return Hit(**base)


HIT_M = dict(chunk_id="c0031", text="m) Chở trẻ em;", tu="điểm l khoản 3 Điều 6", den="điểm m khoản 3 Điều 6",
             tieu_de_dieu={"6": "Xử phạt xe ô tô"}, sua_doi=[NOTE_M], cau_dan="", cau_dan_vi_tri="",
             khoan=["khoản 3 Điều 6"], diem=["điểm l khoản 3 Điều 6", "điểm m khoản 3 Điều 6"])

TRANSITION = {"van_ban": ND238, "vi_tri": "Điều 21", "nguyen_van": ["Trường hợp ... áp dụng nghị định đang có hiệu lực."],
              "hieu_luc_tu": "2026-08-15", "hieu_luc_nguyen_van": "1. ... từ ngày 15 tháng 8 năm 2026."}
OLD = {"điểm m khoản 3 Điều 6": {"lines": ["m) Bản gốc hoặc không sử dụng thiết bị an toàn;"],
                                 "cau_dan": ["3. Phạt tiền từ 800.000 đồng đến 1.000.000 đồng:"], "moi": False}}
LAW = {"điểm h khoản 2 Điều 7": {"lines": ["h) Không đội mũ bảo hiểm;"], "sua_doi": []},
       "khoản 2 Điều 7": {"lines": ["2. Phạt tiền từ 400.000 đồng đến 600.000 đồng:"], "sua_doi": []},
       "điểm m khoản 3 Điều 6": {"lines": ["m) Chở trẻ em;"], "sua_doi": [{k: NOTE_M[k] for k in ("loai", "can_cu")}]},
       "khoản 3 Điều 6": {"lines": ["3. Phạt tiền từ 800.000 đồng đến 1.000.000 đồng:"], "sua_doi": []}}


# Thay các bảng đọc từ vectorstore/ bằng dữ liệu giả
@pytest.fixture
def fake_tables(monkeypatch):
    monkeypatch.setattr(pipeline, "transition", lambda: TRANSITION)
    monkeypatch.setattr(pipeline, "law_text_old", lambda: OLD)
    monkeypatch.setattr(pipeline, "law_text", lambda: LAW)


# ---------- build_prompt ----------

def test_build_prompt_basic():
    p = build_prompt("Không đội mũ bảo hiểm phạt bao nhiêu?", [make_hit()], today=date(2026, 12, 16))
    assert p.startswith("TÀI LIỆU [1]")
    assert "Câu dẫn khoản 2 Điều 7: 2. Phạt tiền từ 400.000" in p      # câu dẫn khoản đứng trước nội dung (2.0)
    assert "Vị trí: từ điểm g khoản 2 Điều 7 đến điểm h khoản 2 Điều 7" in p
    assert p.endswith("CÂU HỎI: Không đội mũ bảo hiểm phạt bao nhiêu?")


def test_build_prompt_other_decree_warning():
    hit = make_hit(tieu_de_dieu={"52": "Sửa đổi, bổ sung một số điều của Nghị định số 100/2019/NĐ-CP"})
    assert "KHÔNG phải của Nghị định 168/2024/NĐ-CP" in build_prompt("Điều 7 có bị bãi bỏ không?", [hit])
    assert amend_warning({"6": "Xử phạt xe ô tô"}) == ""


def test_hieu_luc_lines_compares_dates_in_code():
    rule = [{"vi_tri": "điểm k khoản 7 Điều 26", "can_cu": "khoản 4 Điều 53", "tu_ngay": "2029-01-01", "nguyen_van": "x"}]
    assert "CHƯA có hiệu lực" in hieu_luc_lines(rule, date(2026, 12, 16))
    assert "đã có hiệu lực" in hieu_luc_lines(rule, date(2029, 1, 1))


def test_build_prompt_transition_only_when_dated(fake_tables):
    dated = build_prompt("Tháng 3 năm 2026 chở trẻ em ngồi ghế trước phạt thế nào?", [make_hit(**HIT_M)])
    assert "QUY ĐỊNH CHUYỂN TIẾP (Điều 21" in dated and "15/08/2026" in dated
    assert "NGUYÊN VĂN TRƯỚC SỬA ĐỔI" in dated and "m) Bản gốc hoặc không sử dụng" in dated   # 2.7b
    plain = build_prompt("Chở trẻ em ngồi ghế trước phạt thế nào?", [make_hit(**HIT_M)])
    assert "QUY ĐỊNH CHUYỂN TIẾP" not in plain and "NGUYÊN VĂN TRƯỚC SỬA ĐỔI" not in plain
    no_amend = build_prompt("Tháng 3 năm 2026 không đội mũ bảo hiểm?", [make_hit()])   # chunk không bị NĐ 238 sửa
    assert "QUY ĐỊNH CHUYỂN TIẾP" not in no_amend


@pytest.mark.parametrize("q, dated", [
    ("Tháng 3 năm 2026 tôi lái ô tô", True), ("vi phạm ngày 12/5 thì sao", True), ("năm ngoái tôi vượt đèn đỏ", True),
    ("Xe máy không đội mũ bảo hiểm phạt bao nhiêu?", False), ("chạy quá tốc độ 25 km/h", False),
])
def test_time_re(q, dated):
    assert bool(TIME_RE.search(q)) is dated


def test_amended_positions_drop_children():
    notes = [{"vi_tri": v, "loai": "sua_doi", "can_cu": f"x {ND238}"}
             for v in ["khoản 3 Điều 42", "điểm a khoản 3 Điều 42", "điểm m khoản 3 Điều 6"]]
    assert amended_positions([make_hit(sua_doi=notes)]) == ["khoản 3 Điều 42", "điểm m khoản 3 Điều 6"]


# ---------- kiểm tra trích dẫn (2.6) ----------

def test_positions_with_parents():
    assert positions("điểm a, điểm b khoản 2 Điều 6") == {
        "Điều 6", "khoản 2 Điều 6", "điểm a khoản 2 Điều 6", "điểm b khoản 2 Điều 6"}
    assert positions("theo Điều 21 Nghị định số 238") == {"Điều 21"}


@pytest.mark.parametrize("answer, citations, blocked, unverified", [
    ("Phạt ... (điểm h khoản 2 Điều 7).", ["điểm h khoản 2 Điều 7"], [], []),                       # đúng
    ("Phạt ... (điểm z khoản 2 Điều 7).", ["điểm z khoản 2 Điều 7"],
     ["điểm z khoản 2 Điều 7"], ["điểm z khoản 2 Điều 7"]),                                         # điểm bịa
    ("Theo khoản 3 Điều 99.", ["khoản 3 Điều 99"], ["khoản 3 Điều 99", "Điều 99"], ["khoản 3 Điều 99"]),  # Điều bịa
    ("Xem khoản 5 Điều 44.", ["khoản 5 Điều 44"], [], ["khoản 5 Điều 44"]),     # có nhắc trong chữ tài liệu, không phải chunk
    ("Theo khoản 3 Điều 7 Nghị định số 100/2019/NĐ-CP.", ["khoản 3 Điều 7 Nghị định số 100/2019/NĐ-CP"], [], []),
])
def test_check_citations(answer, citations, blocked, unverified):
    hit = make_hit()
    # chữ tài liệu có nhắc vị trí khác: khoản 5 Điều 44 (NĐ 168), khoản 3 Điều 7 trong đoạn trích NĐ 100 (Điều 52)
    prompt = build_prompt("q", [hit]) + "\nviệc tạm giữ theo khoản 5 Điều 44\n1. Sửa đổi khoản 3 Điều 7 như sau:"
    assert check_citations(answer, citations, [hit], prompt) == (blocked, unverified)


# ---------- tra nguyên văn (2.5, 2.7, 2.7b) ----------

def test_source_texts_point_with_lead(fake_tables):
    sources, not_found = source_texts(["điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP", "điểm h khoản 2 Điều 7",
                                       "điểm q khoản 9 Điều 7"], [make_hit()])
    assert not_found == ["điểm q khoản 9 Điều 7"]
    assert len(sources) == 1                                        # trùng vị trí -> 1 lần
    s = sources[0]
    assert s["van_ban"] == "Nghị định 168/2024/NĐ-CP"
    assert s["cau_dan"] == ["2. Phạt tiền từ 400.000 đồng đến 600.000 đồng:"]
    assert s["noi_dung"] == ["h) Không đội mũ bảo hiểm;"]
    assert s["chuyen_tiep"] == {} and s["truoc_sua_doi"] == {}


def test_source_texts_amended_point(fake_tables):
    hits = [make_hit(**HIT_M)]
    s = source_texts(["điểm m khoản 3 Điều 6"], hits, dated=True)[0][0]
    assert s["chuyen_tiep"]["vi_tri"] == "Điều 21"
    assert s["truoc_sua_doi"] == OLD["điểm m khoản 3 Điều 6"]
    assert source_texts(["điểm m khoản 3 Điều 6"], hits)[0][0]["truoc_sua_doi"] == {}   # không nhắc thời điểm


def test_source_texts_skips_other_decree(fake_tables):
    assert source_texts(["khoản 3 Điều 7 Nghị định số 100/2019/NĐ-CP"], [make_hit()]) == ([], [])


# ---------- lỗi Gemini (3.4) ----------

# Tạo lỗi API giả giống SDK google-genai trả về
def api_error(code: int, status: str):
    from google.genai import errors
    return errors.APIError(code, {"error": {"code": code, "status": status, "message": "x"}})


@pytest.mark.parametrize("code, status, kind", [(429, "RESOURCE_EXHAUSTED", "quota"), (503, "UNAVAILABLE", "overloaded"),
                                                (500, "INTERNAL", "overloaded"), (504, "DEADLINE_EXCEEDED", "timeout"),
                                                (400, "INVALID_ARGUMENT", "config"), (403, "PERMISSION_DENIED", "config")])
def test_to_llm_error_api_codes(code, status, kind):
    assert pipeline.to_llm_error(api_error(code, status)).kind == kind


def test_to_llm_error_timeout_and_bad_json():
    import httpx
    assert pipeline.to_llm_error(httpx.ReadTimeout("slow")).kind == "timeout"
    with pytest.raises(Exception) as bad:
        pipeline.LLMOutput.model_validate_json("không phải JSON")
    assert pipeline.to_llm_error(bad.value).kind == "bad_output"


def test_generate_wraps_sdk_error(monkeypatch):
    def boom(**kwargs):
        raise api_error(503, "UNAVAILABLE")
    fake = type("C", (), {"models": type("M", (), {"generate_content": staticmethod(boom)})()})()
    monkeypatch.setattr(pipeline, "get_client", lambda: fake)
    with pytest.raises(pipeline.LLMError) as e:
        pipeline.generate("prompt")
    assert e.value.kind == "overloaded" and "503" in str(e.value)


def test_get_client_without_key(monkeypatch):
    pipeline.get_client.cache_clear()          # get_client có lru_cache: xóa để chạy lại thật
    monkeypatch.setattr(pipeline, "GEMINI_API_KEY", "")
    with pytest.raises(pipeline.LLMError) as e:
        pipeline.get_client()
    assert e.value.kind == "config"
    assert "Secrets" in str(e.value) and ".env" in str(e.value)   # 9.3: chỉ cách sửa cho cả máy local lẫn HF
    pipeline.get_client.cache_clear()
