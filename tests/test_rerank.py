# Bước 6.3: test reranker bằng mô hình giả (không tải bge-reranker thật) + retrieve() có bật reranker
import pytest

from src.rag import pipeline
from src.rag.rerank import CANDIDATES, rerank, rerank_on
from tests.test_hybrid import fake_store  # noqa: F401  (fixture collection giả 3 chunk)


# Mô hình giả: điểm = số từ của câu hỏi có trong chunk; ghi lại các cặp đã chấm
class FakeReranker:
    def __init__(self):
        self.pairs = []

    def predict(self, pairs, batch_size, show_progress_bar):
        self.pairs += pairs
        return [sum(w in text for w in q.split()) for q, text in pairs]


def hit(cid: str, text: str, score: float):
    return pipeline.Hit(cid, score, text, cid, cid, "s", {}, [])


# Xếp lại theo điểm reranker, giữ k chunk; score cosine không đổi; điểm reranker gán vào hit
def test_rerank_orders_by_model_score():
    hits = [hit("a", "thắt dây an toàn", 0.7), hit("b", "người lái không đội mũ", 0.6), hit("c", "đội mũ", 0.5)]
    out = rerank("không đội mũ", hits, 2, FakeReranker())
    assert [h.chunk_id for h in out] == ["b", "c"]
    assert [h.rerank for h in out] == [3, 2] and out[0].score == 0.6
    assert rerank("x", [], 5, FakeReranker()) == []


# RERANK bật / tắt; mặc định off; sai giá trị thì báo lỗi
def test_rerank_env(monkeypatch):
    monkeypatch.delenv("RERANK", raising=False)
    assert rerank_on() is False
    monkeypatch.setenv("RERANK", "on")
    assert rerank_on() is True
    monkeypatch.setenv("RERANK", "yes")
    with pytest.raises(RuntimeError, match="không hợp lệ"):
        rerank_on()


# retrieve có reranker: chấm hết ứng viên (tối đa CANDIDATES) rồi mới cắt k; tắt reranker thì không gọi mô hình
@pytest.mark.parametrize("mode", ["semantic", "hybrid"])
def test_retrieve_with_rerank(fake_store, monkeypatch, mode):  # noqa: F811
    fake = FakeReranker()
    monkeypatch.setattr("src.rag.rerank.get_reranker", lambda: fake)
    monkeypatch.setenv("RETRIEVAL", mode)
    monkeypatch.setenv("RERANK", "on")
    hits = pipeline.retrieve("thắt dây đai an toàn", 1)
    assert [h.chunk_id for h in hits] == ["k3"] and hits[0].rerank == 5   # đủ 5 từ của câu hỏi
    assert len(fake.pairs) == min(3, CANDIDATES)        # cả 3 chunk giả đều được chấm, không chỉ k=1
    monkeypatch.setenv("RERANK", "off")
    fake.pairs.clear()
    assert pipeline.retrieve("thắt dây đai an toàn", 1)[0].rerank is None and fake.pairs == []
