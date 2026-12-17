# Bước 6.1: test chunker theo Điều/khoản trên nghị định thu nhỏ (conftest) + cách chọn collection theo CHUNKING
import pytest

from src.indexing.build_index import CHUNKINGS, chunking, collection_name
from src.ingest.chunker_khoan import check, make_chunks

TITLE_6 = "Điều 6. Xử phạt người điều khiển xe ô tô"
LEAD_6_1 = "1. Phạt tiền từ 400.000 đồng đến 600.000 đồng"


# Mỗi khoản 1 chunk, theo thứ tự; tiêu đề Chương / Điều đi chung với khoản đầu, không đứng riêng
def test_one_chunk_per_clause(blocks):
    chunks = make_chunks(blocks)
    assert [(c.tu, c.den) for c in chunks] == [
        ("khoản 1 Điều 6", "điểm b khoản 1 Điều 6"), ("khoản 2 Điều 6", "điểm m khoản 2 Điều 6"),
        ("khoản 1 Điều 52", "khoản 1 Điều 52"), ("khoản 2 Điều 52", "khoản 2 Điều 52"),
        ("khoản 1 Điều 53", "khoản 1 Điều 53"), ("khoản 4 Điều 53", "khoản 4 Điều 53")]
    assert chunks[0].text.startswith("Chương I\nQUY ĐỊNH CHUNG\n" + TITLE_6 + "\n" + LEAD_6_1)
    assert check(chunks, blocks) == []


# Khoản không chứa dòng tên Điều -> gắn tên Điều lên đầu (nguyên văn), để chunk biết loại xe
def test_title_added_to_later_clauses(blocks):
    second = make_chunks(blocks)[1]
    assert second.text.split("\n")[:2] == [TITLE_6, blocks[6].text]


# Đoạn trích văn bản khác ("“3. ...") nằm chung chunk với khoản chứa nó, không tách thành khoản riêng
def test_quoted_text_stays_in_its_clause(blocks):
    quoted = make_chunks(blocks)[2]
    assert quoted.co_trich_dan and "“3. Nội dung trích dẫn" in quoted.text and quoted.dieu == [52]


# Khoản dài bị tách theo nhóm điểm: phần sau có tên Điều + câu dẫn khoản (mức phạt), không cắt giữa 1 điểm
def test_long_clause_split_by_points(blocks):
    chunks = make_chunks(blocks, max_chars=150)
    first, second = chunks[0], chunks[1]
    assert (first.den, second.tu) == ("điểm a khoản 1 Điều 6", "điểm b khoản 1 Điều 6")
    assert second.text.split("\n") == [TITLE_6, blocks[3].text, blocks[5].text]
    assert check(chunks, blocks, max_chars=150) == []


# check() bắt được chunk bị đổi chữ, thiếu khối và dòng gắn thêm không phải nguyên văn
def test_check_catches_problems(blocks):
    chunks = make_chunks(blocks)
    chunks[1].text = chunks[1].text.replace("800.000", "900.000")
    assert any("khác nguyên văn" in p for p in check(chunks, blocks))
    chunks = make_chunks(blocks)
    del chunks[2]
    assert any("thiếu / lặp" in p for p in check(chunks, blocks))
    chunks = make_chunks(blocks)
    chunks[1].text = "Điều 6. Tiêu đề bịa\n" + chunks[1].text
    assert any("không phải nguyên văn" in p for p in check(chunks, blocks))


# CHUNKING chọn collection; mặc định khoan (6.1); sai tên thì báo lỗi
def test_chunking_selects_collection(monkeypatch):
    monkeypatch.delenv("CHUNKING", raising=False)
    assert chunking() == "khoan" and collection_name() == "nd168_khoan"
    assert CHUNKINGS["khoan"]["chunk_overlap"] == 0
    monkeypatch.setenv("CHUNKING", "char")
    assert collection_name() == "nd168_char1000"
    monkeypatch.setenv("CHUNKING", "dieu")
    with pytest.raises(RuntimeError, match="không hợp lệ"):
        chunking()
