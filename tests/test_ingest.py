# Bước 2.8: test loader, cleaner, structure, chunker
import pytest
from docx import Document

from src.ingest.chunker import REPEALED_MARK, block_line, build_text, check, make_chunks
from src.ingest.cleaner import CleanBlock, check_same_words, clean_blocks, normalize, split_notes, unique
from src.ingest.loader import SOURCE_DOCX, Block, load_docx
from src.ingest.structure import TaggedBlock, tag_blocks

from tests.conftest import ND238, SOURCE


# ---------- loader ----------

# Tạo file Word nhỏ: đoạn, đoạn rỗng, bảng, đoạn có tab -> đọc đúng thứ tự, bỏ khối rỗng, giữ tab
def test_load_docx_keeps_order_skips_empty(tmp_path):
    doc = Document()
    doc.add_paragraph("Điều 1. Phạm vi điều chỉnh")
    doc.add_paragraph("")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Ô 1"
    table.cell(0, 1).text = "Ô 2"
    p = doc.add_paragraph("1.")
    p.add_run().add_tab()
    p.add_run("Nội dung")
    path = tmp_path / "mau.docx"
    doc.save(path)

    blocks = load_docx(path, "mẫu")
    assert [b.kind for b in blocks] == ["para", "table", "para"]
    assert blocks[0].text == "Điều 1. Phạm vi điều chỉnh"
    assert blocks[1].text == "Ô 1 | Ô 2"
    assert blocks[2].text == "1.\tNội dung"
    assert [b.index for b in blocks] == [0, 1, 2]
    assert all(b.source == "mẫu" for b in blocks)


def test_load_docx_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_docx(tmp_path / "khong_co.docx", "x")


# ---------- cleaner ----------

def test_normalize_nfc_nbsp_whitespace():
    decomposed = "\u0110ie\u0302\u0300u 1.\xa0\tPha\u0323t\n tie\u0302\u0300n "   # NFD + NBSP + tab + xuống dòng
    assert normalize(decomposed) == "Điều 1. Phạt tiền"


def test_split_notes_all_kinds():
    text = (f"a) Nội dung; (Được sửa đổi, bổ sung bởi khoản 2 Điều 2 {ND238})"
            f" (Được bãi bỏ bởi khoản 17 Điều 19 {ND238})")
    clean, notes = split_notes(text)
    assert clean == "a) Nội dung;"
    assert notes == [{"loai": "sua_doi", "can_cu": f"khoản 2 Điều 2 {ND238}"},
                     {"loai": "bai_bo", "can_cu": f"khoản 17 Điều 19 {ND238}"}]


def test_check_same_words_detects_changed_text():
    raw = f"a) Nội dung (Được bổ sung bởi khoản 1 Điều 2 {ND238})"
    text, notes = split_notes(normalize(raw))
    assert check_same_words(raw, text, notes)
    assert not check_same_words(raw, text + "x", notes)       # thêm 1 chữ -> phải phát hiện


def test_unique_keeps_order():
    a, b = {"loai": "sua_doi", "can_cu": "A"}, {"loai": "bo_sung", "can_cu": "B"}
    assert unique([a, b, dict(a)]) == [a, b]


def test_clean_blocks_drops_tables_and_reports_no_changed_words():
    raw = [Block(0, "para", "Điều 1.\xa0Tên", "s"), Block(1, "table", "x | y", "s"),
           Block(2, "para", f"a) Nội dung (Được bổ sung bởi khoản 1 Điều 2 {ND238})", "s")]
    out, stats = clean_blocks(raw)
    assert [c.index for c in out] == [0, 2]
    assert out[0].text == "Điều 1. Tên"
    assert out[1].sua_doi == [{"loai": "bo_sung", "can_cu": f"khoản 1 Điều 2 {ND238}"}]
    assert stats["bảng bị bỏ"] == 1 and stats["đổi chữ"] == []


# ---------- structure ----------

def test_tag_positions(by_vi_tri):
    assert by_vi_tri["điểm b khoản 1 Điều 6"].text.startswith("b) Dừng xe")
    assert by_vi_tri["khoản 2 Điều 6"].text.startswith("2. Phạt tiền từ 800.000")
    assert by_vi_tri["Điều 6"].tieu_de_dieu == "Xử phạt người điều khiển xe ô tô"


def test_tag_chuong_title(blocks):
    assert blocks[0].vi_tri == "Chương I"
    assert blocks[2].chuong == "I" and blocks[2].ten_chuong == "QUY ĐỊNH CHUNG"


def test_quoted_blocks_do_not_move_position(blocks):
    quoted = [b for b in blocks if b.trich_dan]
    assert [b.text[:4] for b in quoted] == ["“3. ", "a) Đ"]
    # Đoạn trích "3. ..." / "a) ..." là của NĐ 100, vẫn thuộc khoản 1 Điều 52 (không thành khoản 3 / điểm a)
    assert all(b.vi_tri == "khoản 1 Điều 52" for b in quoted)
    after = blocks[blocks.index(quoted[-1]) + 1]
    assert not after.trich_dan and after.vi_tri == "khoản 2 Điều 52"


def test_repealed_point_without_text():
    out = tag_blocks([CleanBlock(0, "Điều 9. X", "s"), CleanBlock(1, "1. Khoản", "s"), CleanBlock(2, "d)", "s")])
    assert out[2].vi_tri == "điểm d khoản 1 Điều 9"


# ---------- chunker ----------

def test_block_line_marks_repealed():
    b = TaggedBlock(0, "d)", "s", [{"loai": "bai_bo", "can_cu": "x"}])
    assert block_line(b) == "d)" + REPEALED_MARK


def test_make_chunks_covers_all_text(blocks):
    chunks = make_chunks(blocks, size=200, overlap=30)
    assert len(chunks) > 3
    assert check(chunks, blocks, 200) == []               # không quá dài, không đổi chữ, phủ hết văn bản
    assert all(c.so_ky_tu <= 200 for c in chunks)
    assert [c.chunk_id for c in chunks[:2]] == ["c0001", "c0002"]
    assert all(c.block_index[0] <= c.block_index[1] for c in chunks)


def test_make_chunks_metadata(blocks):
    chunks = make_chunks(blocks, size=200, overlap=30)
    with_note = [c for c in chunks if c.sua_doi]
    assert with_note and with_note[0].sua_doi[0]["vi_tri"] == "điểm m khoản 2 Điều 6"
    assert any(c.co_trich_dan for c in chunks)
    full, _ = build_text(blocks)
    assert all(c.text in full for c in chunks)


def test_check_reports_changed_chunk(blocks):
    chunks = make_chunks(blocks, size=200, overlap=30)
    chunks[1].text = "CHỮ LẠ " + chunks[1].text                # giả lập chunk bị đổi chữ
    assert any("không tìm thấy" in p for p in check(chunks, blocks, 200))


# ---------- dữ liệu thật (đọc file Word, không embed) ----------

@pytest.mark.skipif(not SOURCE_DOCX.exists(), reason="chưa có file hợp nhất")
def test_real_docx_clean_and_structure():
    cleaned, stats = clean_blocks(load_docx())
    assert stats["đổi chữ"] == []                            # làm sạch không đổi chữ nào của luật
    blocks = tag_blocks(cleaned)
    assert {b.dieu for b in blocks if b.dieu} == set(range(1, 56))   # đủ Điều 1 -> 55
    assert all(b.source == blocks[0].source for b in blocks)
