# Bước 6.2: test BM25, RRF, chọn RETRIEVAL và retrieve() lai bằng collection giả (không mở Chroma, không embed thật)
import numpy as np
import pytest

from src.rag import pipeline
from src.rag.hybrid import BM25, rrf, retrieval, tokens

DOCS = {"k1": "Điều 7. Xe mô tô\nh) Không đội mũ bảo hiểm cho người đi mô tô",
        "k2": "Điều 7. Xe mô tô\ni) Chở người ngồi trên xe không đội mũ bảo hiểm",
        "k3": "Điều 6. Xe ô tô\na) Không thắt dây đai an toàn khi điều khiển xe chạy trên đường"}


# Âm tiết viết thường + cặp âm tiết liền nhau, giữ dấu tiếng Việt
def test_tokens_syllables_and_pairs():
    assert tokens("Mũ bảo hiểm") == ["mũ", "bảo", "hiểm", "mũ_bảo", "bảo_hiểm"]


# Chunk chứa từ khóa của câu hỏi đứng đầu; chunk không có từ nào thì không có mặt
def test_bm25_ranks_keyword_match_first():
    bm = BM25(list(DOCS), list(DOCS.values()))
    assert bm.rank("thắt dây an toàn")[0] == "k3"
    assert "k3" not in bm.rank("mũ bảo hiểm") and set(bm.rank("mũ bảo hiểm")) == {"k1", "k2"}
    assert bm.rank("phở bò") == []


# Từ hiếm (có ở ít chunk) được tính nặng hơn từ phổ biến
def test_bm25_rare_terms_weigh_more():
    bm = BM25(list(DOCS), list(DOCS.values()))
    assert bm.idf["thắt"] > bm.idf["xe"]


# RRF: chunk đứng cao ở cả 2 bảng lên đầu; chunk chỉ có ở 1 bảng vẫn được giữ
def test_rrf_merges_rankings():
    assert rrf([["a", "b", "c"], ["b", "d"]]) == ["b", "a", "d", "c"]
    assert rrf([["a"], []]) == ["a"]


# RETRIEVAL chọn cách tìm; mặc định hybrid (6.2); sai tên thì báo lỗi
def test_retrieval_env(monkeypatch):
    monkeypatch.delenv("RETRIEVAL", raising=False)
    assert retrieval() == "hybrid"
    monkeypatch.setenv("RETRIEVAL", "semantic")
    assert retrieval() == "semantic"
    monkeypatch.setenv("RETRIEVAL", "bm25")
    with pytest.raises(RuntimeError, match="không hợp lệ"):
        retrieval()


# Collection giả: cosine cố định k3 > k2 > k1 (embedding "nhầm" chunk dây an toàn lên đầu)
class FakeCollection:
    COS = {"k3": 0.70, "k2": 0.65, "k1": 0.60}

    def count(self):
        return len(DOCS)

    def query(self, query_embeddings, n_results, include):
        ids = sorted(self.COS, key=lambda c: -self.COS[c])[:n_results]
        meta = {"tu": "", "den": "", "source": "s", "tieu_de_dieu": "{}", "sua_doi": "[]"}
        return {"ids": [ids], "distances": [[1 - self.COS[c] for c in ids]],
                "metadatas": [[{**meta, "tu": c} for c in ids]], "documents": [[DOCS[c] for c in ids]]}


@pytest.fixture
def fake_store(monkeypatch):
    monkeypatch.setattr(pipeline, "collection", lambda: FakeCollection())
    monkeypatch.setattr(pipeline, "embed_query", lambda q: np.zeros(3))
    monkeypatch.setattr(pipeline, "bm25_index", lambda: BM25(list(DOCS), list(DOCS.values())))


# semantic: theo cosine; hybrid: BM25 kéo chunk mũ bảo hiểm lên, score vẫn là cosine của từng chunk
def test_retrieve_semantic_vs_hybrid(fake_store, monkeypatch):
    monkeypatch.setenv("RETRIEVAL", "semantic")
    assert [h.chunk_id for h in pipeline.retrieve("đội mũ bảo hiểm", 2)] == ["k3", "k2"]
    monkeypatch.setenv("RETRIEVAL", "hybrid")
    hits = pipeline.retrieve("đội mũ bảo hiểm", 2)
    assert {h.chunk_id for h in hits} == {"k1", "k2"}                    # k3 (dây an toàn) bị đẩy ra
    assert {h.chunk_id: h.score for h in hits} == pytest.approx({"k1": 0.60, "k2": 0.65})


# Ngưỡng từ chối dùng cosine cao nhất trong các chunk, không phải chunk đứng đầu
def test_best_score_uses_max_cosine():
    hits = [pipeline.Hit("a", 0.45, "", "", "", "", {}, []), pipeline.Hit("b", 0.55, "", "", "", "", {}, [])]
    assert pipeline.best_score(hits) == 0.55 and pipeline.best_score([]) == 0.0
