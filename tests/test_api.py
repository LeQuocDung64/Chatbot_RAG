# Bước 3.2: test 2 endpoint bằng TestClient (gọi API trong bộ nhớ, không mở cổng mạng).
# ask() và collection() được thay bằng bản giả: không nạp bge-m3, không mở Chroma, không gọi Gemini.
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.api import main
from src.rag.pipeline import NO_INFO, Answer, Hit

from tests.conftest import SOURCE

HIT = Hit(chunk_id="c0051", score=0.72412, text="h) Không đội mũ bảo hiểm;", tu="điểm h khoản 2 Điều 7",
          den="khoản 3 Điều 7", source=SOURCE, tieu_de_dieu={"7": "Xử phạt xe mô tô"}, sua_doi=[])
HIT2 = Hit(chunk_id="c0083", score=0.682, text="...", tu="điểm b khoản 4 Điều 9", den="Điều 10", source=SOURCE,
           tieu_de_dieu={"9": "x"}, sua_doi=[])
SRC = {"vi_tri": "điểm h khoản 2 Điều 7", "van_ban": "Nghị định 168/2024/NĐ-CP",
       "cau_dan": ["2. Phạt tiền từ 400.000 đồng đến 600.000 đồng:"], "noi_dung": ["h) Không đội mũ bảo hiểm;"],
       "sua_doi": [], "hieu_luc": [], "chuyen_tiep": {}, "truoc_sua_doi": {}}


# Thay ask() bằng hàm giả, ghi lại tham số được gọi
@pytest.fixture
def client(monkeypatch):
    calls = []

    def fake_ask(question, k):
        calls.append((question, k))
        if "phở" in question:   # câu ngoài phạm vi: dưới ngưỡng, không gọi Gemini
            return Answer(question, NO_INFO, [HIT2], {"retrieve_ms": 400, "llm_ms": 0, "prompt_chars": 0},
                          llm_skipped=True)
        return Answer(question, "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm h khoản 2 Điều 7).", [HIT, HIT2],
                      {"retrieve_ms": 480, "llm_ms": 3200, "prompt_chars": 7000},
                      used=["c0051"], citations=["điểm h khoản 2 Điều 7"], sources=[SRC])

    monkeypatch.setattr(main, "ask", fake_ask)
    monkeypatch.setattr(main, "collection", lambda: SimpleNamespace(count=lambda: 325, metadata={}))
    monkeypatch.setattr(main, "stale_reasons", lambda meta: [])
    c = TestClient(main.app)
    c.calls = calls
    return c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "embedding_model": main.EMBEDDING_MODEL, "gemini_model": main.GEMINI_MODEL,
                        "collection": "nd168_char1000", "chunks": 325, "index_stale": []}


def test_ask_answer(client):
    r = client.post("/ask", json={"question": "  Xe máy không đội mũ bảo hiểm   phạt bao nhiêu? "})
    assert r.status_code == 200
    assert client.calls == [("Xe máy không đội mũ bảo hiểm phạt bao nhiêu?", 5)]   # đã gộp khoảng trắng, top_k mặc định
    d = r.json()
    assert d["refused"] is False and d["citations"] == ["điểm h khoản 2 Điều 7"]
    assert d["sources"][0]["cau_dan"] == ["2. Phạt tiền từ 400.000 đồng đến 600.000 đồng:"]
    assert [(x["chunk_id"], x["used"]) for x in d["retrieved"]] == [("c0051", True), ("c0083", False)]
    assert d["retrieved"][0]["score"] == 0.7241
    assert d["latency_ms"]["retrieve_ms"] == 480 and d["latency_ms"]["llm_ms"] == 3200
    assert d["latency_ms"]["total_ms"] >= 0


def test_ask_refused_without_llm(client):
    d = client.post("/ask", json={"question": "Cách nấu phở bò ngon", "top_k": 3}).json()
    assert client.calls[-1] == ("Cách nấu phở bò ngon", 3)
    assert d["refused"] is True and d["llm_skipped"] is True and d["answer"] == NO_INFO
    assert d["citations"] == [] and d["sources"] == []


@pytest.mark.parametrize("body", [{"question": "ab"}, {"question": "Xe máy vượt đèn đỏ?", "top_k": 50}, {}])
def test_ask_bad_request_422(client, body):
    r = client.post("/ask", json=body)
    assert r.status_code == 422          # FastAPI chặn theo khuôn AskRequest (3.1), không vào tới ask()
    assert client.calls == []


def test_docs_available(client):
    assert client.get("/openapi.json").json()["paths"].keys() >= {"/ask", "/health"}


def test_json_declares_utf8(client):
    assert client.get("/health").headers["content-type"] == "application/json; charset=utf-8"
