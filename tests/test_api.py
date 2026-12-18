# Bước 3.2: test 2 endpoint bằng TestClient (gọi API trong bộ nhớ, không mở cổng mạng).
# ask() và collection() được thay bằng bản giả: không nạp bge-m3, không mở Chroma, không gọi Gemini.
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.api import main
from src.rag.pipeline import NO_INFO, Answer, Hit, LLMError

from src.utils.logger import read_records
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
def client(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setenv("REQUEST_LOG", str(tmp_path / "requests.jsonl"))   # 7.1: log vào thư mục tạm, không đụng logs/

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
                        "collection": main.collection_name(), "chunks": 325, "index_stale": [],
                        "gemini_key": main.gemini_key_set()}


# /health chỉ báo có / không có key, không lộ giá trị (bước 9.3)
@pytest.mark.parametrize("key, expected", [("AIza-khoa-that-12345", True), ("", False), (None, False),
                                           ("dien_key_cua_ban_vao_day", False)])
def test_health_reports_key_presence(client, monkeypatch, key, expected):
    from src.rag import pipeline
    monkeypatch.setattr(pipeline, "GEMINI_API_KEY", key)
    body = client.get("/health").json()
    assert body["gemini_key"] is expected
    assert not (key and key in str(body))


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
    [log] = read_records()   # 7.1: đúng 1 dòng log cho request này
    assert log["question"] == "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?" and log["status"] == 200
    assert (log["retrieve_ms"], log["llm_ms"], log["refused"], log["llm_skipped"]) == (480, 3200, False, False)
    assert log["total_ms"] == d["latency_ms"]["total_ms"] and log["error"] is None


def test_ask_refused_without_llm(client):
    d = client.post("/ask", json={"question": "Cách nấu phở bò ngon", "top_k": 3}).json()
    assert client.calls[-1] == ("Cách nấu phở bò ngon", 3)
    assert d["refused"] is True and d["llm_skipped"] is True and d["answer"] == NO_INFO
    assert d["citations"] == [] and d["sources"] == []
    [log] = read_records()
    assert (log["refused"], log["llm_skipped"], log["llm_ms"]) == (True, True, 0)


@pytest.mark.parametrize("body", [{"question": "ab"}, {"question": "Xe máy vượt đèn đỏ?", "top_k": 50}, {}])
def test_ask_bad_request_422(client, body):
    r = client.post("/ask", json=body)
    assert r.status_code == 422          # FastAPI chặn theo khuôn AskRequest (3.1), không vào tới ask()
    assert client.calls == []


def test_docs_available(client):
    assert client.get("/openapi.json").json()["paths"].keys() >= {"/ask", "/health"}


def test_json_declares_utf8(client):
    assert client.get("/health").headers["content-type"] == "application/json; charset=utf-8"


# ---------- bước 3.3: nạp 1 lần lúc khởi động (lifespan) ----------

# Thay các hàm nạp nặng bằng bản giả đếm số lần gọi
@pytest.fixture
def loaders(monkeypatch, client):
    count = {"model": 0, "collection": 0, "tables": 0, "warm": 0}

    def bump(name, value=None):
        def f(*args, **kwargs):
            count[name] += 1
            return value
        return f

    fake_col = SimpleNamespace(count=lambda: 325, metadata={})
    monkeypatch.setattr(main, "get_model", bump("model"))
    monkeypatch.setattr(main, "collection", bump("collection", fake_col))
    for name in ("law_text", "law_text_old", "transition"):
        monkeypatch.setattr(main, name, bump("tables", {}))
    monkeypatch.setattr(main, "retrieve", bump("warm"))   # 6.3: chạy thử retrieve (nạp BM25 / reranker)
    return count


def test_lifespan_loads_once_at_startup(client, loaders):
    with TestClient(main.app) as c:            # "with" -> chạy lifespan như khi khởi động server thật
        assert loaders == {"model": 1, "collection": 1, "tables": 3, "warm": 1}   # nạp xong TRƯỚC request đầu
        for _ in range(3):
            assert c.post("/ask", json={"question": "Xe máy vượt đèn đỏ phạt bao nhiêu?"}).status_code == 200
    assert loaders["model"] == 1 and loaders["warm"] == 1   # 3 request: không nạp lại model


def test_lifespan_fails_fast_without_index(monkeypatch, loaders):
    def no_index():
        raise RuntimeError("Chưa có index 'nd168_char1000'. Chạy: python -m src.indexing.build_index")
    monkeypatch.setattr(main, "collection", no_index)
    with pytest.raises(RuntimeError, match="Chưa có index"):
        with TestClient(main.app):
            pass


# ---------- bước 3.4: lỗi Gemini -> mã HTTP rõ ràng ----------

@pytest.mark.parametrize("kind, code", [("quota", 429), ("overloaded", 503), ("timeout", 504),
                                        ("bad_output", 502), ("config", 500)])
def test_ask_llm_error_status(monkeypatch, client, kind, code):
    def failing_ask(question, k):
        raise LLMError(kind, f"Gemini lỗi {kind}")
    monkeypatch.setattr(main, "ask", failing_ask)
    r = client.post("/ask", json={"question": "Xe máy vượt đèn đỏ phạt bao nhiêu?"})
    assert r.status_code == code
    assert r.json() == {"kind": kind, "message": f"Gemini lỗi {kind}"}   # đúng khuôn ErrorDetail, không traceback
    assert r.headers["content-type"] == "application/json; charset=utf-8"
    [log] = read_records()   # 7.1: request lỗi vẫn được ghi, kèm mã HTTP và loại lỗi
    assert (log["status"], log["error"], log["retrieve_ms"], log["refused"]) == (code, kind, None, None)


def test_docs_list_error_codes(client):
    responses = client.get("/openapi.json").json()["paths"]["/ask"]["post"]["responses"]
    assert {"200", "422", "429", "500", "502", "503", "504"} <= responses.keys()
