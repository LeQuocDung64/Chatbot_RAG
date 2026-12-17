# Bước 3.1: test khuôn dữ liệu vào / ra của API (không chạy server, không gọi Gemini)
import pytest
from pydantic import ValidationError

from src.api.schemas import AskRequest, AskResponse, Latency, Retrieved, Source
from src.rag.pipeline import TOP_K


def test_ask_request_defaults_and_strip():
    r = AskRequest(question="  Xe máy   vượt đèn đỏ\n phạt bao nhiêu? ")
    assert r.question == "Xe máy vượt đèn đỏ phạt bao nhiêu?"     # gộp khoảng trắng thừa
    assert r.top_k == TOP_K


@pytest.mark.parametrize("body", [
    {"question": ""},                                   # rỗng
    {"question": "      "},                             # chỉ dấu cách
    {"question": "ab"},                                 # quá ngắn
    {"question": "x" * 501},                            # quá dài
    {"question": "Xe máy vượt đèn đỏ?", "top_k": 0},     # top_k ngoài 1..10
    {"question": "Xe máy vượt đèn đỏ?", "top_k": 11},
    {},                                                 # thiếu question
])
def test_ask_request_rejects_bad_input(body):
    with pytest.raises(ValidationError):
        AskRequest(**body)


# Source nhận đúng dict mà source_texts (bước 2.5, 2.7, 2.7b) trả về
def test_source_accepts_pipeline_dict():
    s = Source(**{"vi_tri": "điểm h khoản 2 Điều 7", "van_ban": "Nghị định 168/2024/NĐ-CP",
                  "cau_dan": ["2. Phạt tiền từ 400.000 đồng đến 600.000 đồng:"], "noi_dung": ["h) Không đội mũ;"],
                  "sua_doi": [], "hieu_luc": [], "chuyen_tiep": {}, "truoc_sua_doi": {}})
    assert s.noi_dung == ["h) Không đội mũ;"]
    assert Source(vi_tri="Điều 7", van_ban="x").cau_dan == []   # trường phụ có giá trị mặc định


def test_ask_response_json_roundtrip():
    resp = AskResponse(
        question="q", answer="Phạt tiền ...", refused=False, citations=["điểm h khoản 2 Điều 7"],
        sources=[Source(vi_tri="điểm h khoản 2 Điều 7", van_ban="Nghị định 168/2024/NĐ-CP")],
        retrieved=[Retrieved(chunk_id="c0051", score=0.724, tu="điểm h khoản 2 Điều 7", den="khoản 3 Điều 7", used=True)],
        llm_skipped=False, not_found=[], unverified=[], blocked=[],
        latency_ms=Latency(retrieve_ms=500, llm_ms=3000, total_ms=3510))
    data = resp.model_dump()
    assert data["retrieved"][0]["used"] is True and data["latency_ms"]["total_ms"] == 3510
    assert AskResponse.model_validate_json(resp.model_dump_json()) == resp   # JSON đi -> về không mất gì


def test_ask_response_requires_all_fields():
    with pytest.raises(ValidationError):
        AskResponse(question="q", answer="a")


# ---------- bước 3.5: khuôn con có kiểu rõ ràng (Swagger hiện đúng tên trường) ----------

def test_source_typed_children():
    s = Source(vi_tri="điểm m khoản 3 Điều 6", van_ban="Nghị định 168/2024/NĐ-CP", noi_dung=["m) ..."],
               sua_doi=[{"loai": "sua_doi", "can_cu": "khoản 4 Điều 1 Nghị định số 238/2026/NĐ-CP"}],
               chuyen_tiep={"van_ban": "Nghị định số 238/2026/NĐ-CP", "vi_tri": "Điều 21", "nguyen_van": ["..."],
                            "hieu_luc_tu": "2026-08-15", "hieu_luc_nguyen_van": "1. ..."},
               truoc_sua_doi={"lines": ["m) cũ"], "cau_dan": ["3. Phạt tiền ..."], "moi": False})
    assert s.sua_doi[0].can_cu.startswith("khoản 4 Điều 1")
    assert s.chuyen_tiep.hieu_luc_tu == "2026-08-15" and s.truoc_sua_doi.moi is False


def test_source_empty_dict_becomes_null():
    s = Source(vi_tri="x", van_ban="y", chuyen_tiep={}, truoc_sua_doi={})   # pipeline trả {} khi không có
    assert s.chuyen_tiep is None and s.truoc_sua_doi is None


def test_source_rejects_wrong_shape():
    with pytest.raises(ValidationError):
        Source(vi_tri="x", van_ban="y", sua_doi=[{"loai": "sua_doi"}])   # thiếu can_cu


def test_openapi_has_no_untyped_dict():
    from fastapi.testclient import TestClient
    from src.api.main import app
    r = TestClient(app).get("/openapi.json")
    assert "additionalProperties" not in r.text                   # Swagger sẽ không hiện "additionalProp1"
    assert {"AmendNote", "EffectRule", "Transition", "OldText"} <= r.json()["components"]["schemas"].keys()
