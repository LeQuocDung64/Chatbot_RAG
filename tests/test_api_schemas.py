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
