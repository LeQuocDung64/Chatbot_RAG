# Bước 2.8: test các hàm metadata của build_index (câu dẫn, hiệu lực riêng, khoản/điểm, bảng nguyên văn, bản gốc)
import json
from types import SimpleNamespace

from src.indexing.build_index import (cau_dan_for, clean_orphan_dirs, hieu_luc_for, hieu_luc_rules, is_within,
                                      khoan_diem_for, khoan_leads, law_text_map, old_law_text, orphan_dirs,
                                      to_metadata)
from src.ingest.chunker import make_chunks
from src.ingest.cleaner import CleanBlock
from src.ingest.structure import tag_blocks

from tests.conftest import ND238


# Chunk giả: chỉ cần khối đầu / cuối và chữ
def fake_chunk(first, last, text=""):
    return SimpleNamespace(block_index=[first, last], text=text)


# ---------- câu dẫn khoản (2.0) ----------

def test_cau_dan_for_chunk_starting_mid_clause(blocks):
    by_index, leads = {b.index: b for b in blocks}, khoan_leads(blocks)
    pos, line = cau_dan_for(fake_chunk(5, 5, "b) Dừng xe không sát theo lề đường phía bên phải;"), by_index, leads)
    assert pos == "khoản 1 Điều 6"
    assert line.startswith("1. Phạt tiền từ 400.000 đồng đến 600.000 đồng")


def test_cau_dan_for_not_needed(blocks):
    by_index, leads = {b.index: b for b in blocks}, khoan_leads(blocks)
    assert cau_dan_for(fake_chunk(3, 5, blocks[3].text), by_index, leads) == ("", "")   # chunk bắt đầu đúng câu dẫn
    assert cau_dan_for(fake_chunk(4, 5, blocks[3].text + "\n" + blocks[4].text), by_index, leads) == ("", "")  # đã chứa


def test_khoan_leads_ignore_quoted(blocks):
    leads = khoan_leads(blocks)
    assert (52, "1") in leads and leads[(52, "1")].text.startswith("1. Sửa đổi")
    assert (52, "3") not in leads                       # "“3. ..." trong ngoặc kép không phải khoản của văn bản này


# ---------- hiệu lực riêng (2.0d) ----------

def test_hieu_luc_rules_and_for(blocks):
    rules = hieu_luc_rules(blocks)
    assert set(rules) == {(26, "7", "k"), (26, "7", "l")}
    r = rules[(26, "7", "k")][0]
    assert r["tu_ngay"] == "2029-01-01" and r["can_cu"] == "khoản 4 Điều 53"
    assert r["vi_tri"] == "điểm k khoản 7 Điều 26"
    assert "01 tháng 01 năm 2029" in r["nguyen_van"]

    pts = tag_blocks([CleanBlock(0, "Điều 26. X", "s"), CleanBlock(1, "7. Phạt", "s"), CleanBlock(2, "k) A;", "s"),
                      CleanBlock(3, "l) B;", "s")])
    got = hieu_luc_for(fake_chunk(0, 3), {b.index: b for b in pts}, rules)   # duyệt cả khối giữa đầu và cuối
    assert [x["vi_tri"] for x in got] == ["điểm k khoản 7 Điều 26", "điểm l khoản 7 Điều 26"]


# ---------- khoản / điểm trong chunk (2.1) ----------

def test_khoan_diem_for(blocks):
    khoan, diem = khoan_diem_for(fake_chunk(3, 7), {b.index: b for b in blocks})
    assert khoan == ["khoản 1 Điều 6", "khoản 2 Điều 6"]
    assert diem == ["điểm a khoản 1 Điều 6", "điểm b khoản 1 Điều 6", "điểm m khoản 2 Điều 6"]


# ---------- metadata Chroma ----------

def test_to_metadata_only_simple_types(blocks):
    chunk = make_chunks(blocks, size=200, overlap=30)[0]
    meta = to_metadata(chunk, ("khoản 1 Điều 6", "1. Phạt"), [{"vi_tri": "x"}], (["khoản 1 Điều 6"], []))
    assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())   # Chroma không nhận None / list / dict
    assert meta["van_ban"] == "Nghị định 168/2024/NĐ-CP"
    assert json.loads(meta["khoan"]) == ["khoản 1 Điều 6"]


# ---------- bảng nguyên văn (2.5) + bản gốc (2.7b) ----------

def test_law_text_map(blocks):
    law = law_text_map(blocks)
    assert law["điểm m khoản 2 Điều 6"]["sua_doi"] == [{"loai": "sua_doi", "can_cu": f"khoản 2 Điều 2 {ND238}"}]
    assert len(law["khoản 1 Điều 52"]["lines"]) == 3      # câu dẫn + 2 dòng trích dẫn thuộc cùng vị trí
    assert "Chương I" not in law                          # chỉ vị trí trong Điều


def test_is_within():
    assert is_within("điểm a khoản 3 Điều 42", "khoản 3 Điều 42")
    assert is_within("điểm a khoản 3 Điều 42", "Điều 42")
    assert not is_within("điểm a khoản 3 Điều 142", "Điều 42")
    assert not is_within("khoản 13 Điều 42", "khoản 3 Điều 42")


def test_old_law_text(blocks):
    law = law_text_map(blocks)
    law["khoản 1a Điều 6"] = {"lines": ["1a. Phạt cảnh cáo"], "sua_doi": [{"loai": "bo_sung", "can_cu": f"x {ND238}"}]}
    old_blocks = tag_blocks([CleanBlock(0, "Điều 6. X", "s"),
                             CleanBlock(1, "2. Phạt tiền từ 800.000 đồng:", "s"),
                             CleanBlock(2, "m) Bản gốc hoặc không sử dụng thiết bị an toàn;", "s")])
    old = old_law_text(law, old_blocks)
    assert set(old) == {"điểm m khoản 2 Điều 6", "khoản 1a Điều 6"}   # chỉ vị trí bị NĐ 238 đụng tới
    assert old["điểm m khoản 2 Điều 6"] == {"lines": ["m) Bản gốc hoặc không sử dụng thiết bị an toàn;"],
                                            "cau_dan": ["2. Phạt tiền từ 800.000 đồng:"], "moi": False}
    assert old["khoản 1a Điều 6"] == {"lines": [], "cau_dan": [], "moi": True}


# ---------- dọn thư mục vector cũ của Chroma ----------

ACTIVE = "e2217376-d97d-490e-a292-dc8169b30e91"
OLD_ID = "0b2eabf1-5513-419b-878a-7a2cd18dabb9"


# Tạo vectorstore giả: chroma.sqlite3 có bảng segments + các thư mục UUID
def fake_store(tmp_path, segment_ids):
    import sqlite3
    con = sqlite3.connect(tmp_path / "chroma.sqlite3")
    con.execute("CREATE TABLE segments (id TEXT, type TEXT, scope TEXT, collection TEXT)")
    con.executemany("INSERT INTO segments (id) VALUES (?)", [(i,) for i in segment_ids])
    con.commit()
    con.close()
    for name in (ACTIVE, OLD_ID, "khong-phai-uuid"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "data_level0.bin").write_bytes(b"x" * 10)
    return tmp_path


def test_clean_orphan_dirs_keeps_active(tmp_path):
    store = fake_store(tmp_path, [ACTIVE])
    assert [d.name for d in orphan_dirs(store)] == [OLD_ID]
    assert clean_orphan_dirs(store)[0] == 1
    assert sorted(d.name for d in store.iterdir() if d.is_dir()) == [ACTIVE, "khong-phai-uuid"]   # chỉ xóa UUID rác


def test_clean_orphan_dirs_safe_when_unknown(tmp_path):
    assert orphan_dirs(tmp_path) == []                        # chưa có chroma.sqlite3 -> không xóa gì
    store = fake_store(tmp_path, [])
    assert orphan_dirs(store) == []                           # DB không có segment nào -> không xóa gì
