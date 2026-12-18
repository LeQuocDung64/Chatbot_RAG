# Bước 6.5: test từ điển mở rộng truy vấn (từ đời thường -> từ của luật), không nạp model, không mở Chroma
import json

import numpy as np
import pytest

from eval.compare import describe
from src.config import PROCESSED_DIR
from src.rag import pipeline, query_expand
from src.rag.query_expand import SYNONYMS, expand, expand_on, legal_terms

from tests.test_hybrid import fake_store  # noqa: F401  (fixture collection / BM25 giả)

CHUNKS_FILE = PROCESSED_DIR / "03_chunks_khoan.jsonl"


# Mỗi mục từ điển: câu đời thường -> đúng cụm từ luật được ghép thêm
@pytest.mark.parametrize("question, legal", [
    ("Xe máy vượt đèn đỏ phạt bao nhiêu?", ["xe mô tô, xe gắn máy", "chấp hành hiệu lệnh của đèn tín hiệu giao thông"]),
    ("Ô tô vượt đèn vàng có bị phạt không", ["chấp hành hiệu lệnh của đèn tín hiệu giao thông"]),
    ("Chạy xe không có bằng lái", ["giấy phép lái xe"]),
    ("Quên cà vẹt xe ở nhà", ["chứng nhận đăng ký xe"]),
    ("Không mang giấy tờ xe", ["chứng nhận đăng ký xe"]),
    ("Không chịu thổi cồn khi CSGT yêu cầu", ["người thi hành công vụ", "kiểm tra về nồng độ cồn"]),
    ("Nhậu xong lái ô tô về", ["nồng độ cồn"]),
    ("Ban đêm không bật đèn", ["sử dụng đèn chiếu sáng"]),
])
def test_legal_terms(question, legal):
    assert legal_terms(question) == legal


# Không đụng: xe máy chuyên dùng (Điều 8), xe đạp máy (Điều 9), câu không có từ nào trong từ điển
@pytest.mark.parametrize("question", ["Xe máy chuyên dùng đi vào cao tốc", "Xe đạp máy không đội mũ",
                                      "Ô tô chạy quá tốc độ 25 km/h", "Người đi bộ dưới lòng đường"])
def test_no_expansion(question):
    assert legal_terms(question) == [] and expand(question) == question


# Câu dùng để tìm = câu gốc + (cụm từ luật); không lặp cụm; câu đã có sẵn cụm luật thì không ghép lại
def test_expand_format():
    assert expand("xe máy vượt đèn đỏ") == ("xe máy vượt đèn đỏ (xe mô tô, xe gắn máy; "
                                           "chấp hành hiệu lệnh của đèn tín hiệu giao thông)")
    assert expand("say rượu rồi nhậu tiếp") == "say rượu rồi nhậu tiếp (nồng độ cồn)"
    assert legal_terms("Say rượu, nồng độ cồn vượt quá 0,4 mg") == []
    assert expand("XE MÁY") == "XE MÁY (xe mô tô, xe gắn máy)"   # không phân biệt hoa thường


# Cụm từ luật phải có NGUYÊN VĂN trong luật (không thì ghép thêm cũng vô ích)
@pytest.mark.skipif(not CHUNKS_FILE.exists(), reason="chưa chạy chunker_khoan")
def test_legal_terms_exist_in_law():
    text = "\n".join(json.loads(line)["text"] for line in CHUNKS_FILE.read_text(encoding="utf-8").splitlines())
    missing = [legal for _, legal in SYNONYMS if legal not in text]
    assert missing == []


# Biến EXPAND: mặc định bật, off thì tắt, giá trị lạ báo lỗi
def test_expand_env(monkeypatch):
    monkeypatch.delenv("EXPAND", raising=False)
    assert expand_on() is (query_expand.DEFAULT_EXPAND == "on")
    monkeypatch.setenv("EXPAND", "off")
    assert expand_on() is False
    monkeypatch.setenv("EXPAND", "yes")
    with pytest.raises(RuntimeError, match="EXPAND"):
        expand_on()


# retrieve(): bật thì embedding + BM25 nhận câu đã mở rộng, tắt thì nhận câu gốc
@pytest.mark.parametrize("mode", ["on", "off"])
def test_retrieve_uses_expanded_query(fake_store, monkeypatch, mode):  # noqa: F811
    seen = []
    monkeypatch.setattr(pipeline, "embed_query", lambda q: seen.append(q) or np.zeros(3))
    real_bm25 = pipeline.bm25_index()
    monkeypatch.setattr(real_bm25, "rank", lambda q, _r=real_bm25.rank: seen.append(q) or _r(q))
    monkeypatch.setattr(pipeline, "bm25_index", lambda: real_bm25)
    monkeypatch.setenv("RETRIEVAL", "hybrid")
    monkeypatch.setenv("EXPAND", mode)
    pipeline.retrieve("xe máy đội mũ bảo hiểm", 2)
    want = "xe máy đội mũ bảo hiểm (xe mô tô, xe gắn máy)" if mode == "on" else "xe máy đội mũ bảo hiểm"
    assert seen == [want, want]


# Bảng so sánh ghi "+ expand"; file kết quả trước 6.5 không có trường expand -> coi là tắt
def test_compare_describes_expand():
    assert describe({"chunking": "khoan", "retrieval": "hybrid", "expand": True}) == "khoan hybrid + expand"
    assert describe({"chunking": "khoan", "retrieval": "hybrid"}) == "khoan hybrid"
