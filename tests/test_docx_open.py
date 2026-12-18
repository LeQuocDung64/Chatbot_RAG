# Test bước 9.4: mở file Word có tên mục zip dùng dấu "\" mà không sửa file gốc
import hashlib
import zipfile

import pytest
from docx import Document

from src.config import RAW_DIR
from src.ingest.docx_open import open_docx

ND238 = RAW_DIR / "nd-238-2026.docx"
ALL_DOCX = sorted(RAW_DIR.glob("*.docx"))


# File NĐ 238 đúng là có tên mục dùng "\" (lý do cần open_docx)
def test_nd238_has_backslash_names():
    with zipfile.ZipFile(ND238) as z:
        assert any("\\" in i.orig_filename for i in z.infolist())


# Đọc qua open_docx ra đúng từng đoạn như python-docx đọc trên Windows
@pytest.mark.parametrize("path", ALL_DOCX, ids=lambda p: p.name)
def test_same_paragraphs(path):
    assert [p.text for p in open_docx(path).paragraphs] == [p.text for p in Document(str(path)).paragraphs]


# Không ghi gì vào file gốc
def test_source_file_unchanged():
    before = hashlib.sha256(ND238.read_bytes()).hexdigest()
    open_docx(ND238)
    assert hashlib.sha256(ND238.read_bytes()).hexdigest() == before


# Bản sao trong RAM chỉ còn tên mục chuẩn "/"
def test_copy_has_standard_names(monkeypatch):
    seen = {}
    import docx
    real = docx.Document
    monkeypatch.setattr(docx, "Document", lambda f: seen.setdefault("f", f) and real(f))
    open_docx(ND238)
    with zipfile.ZipFile(seen["f"]) as z:
        names = [i.orig_filename for i in z.infolist()]
    assert names and not any("\\" in n for n in names) and "docProps/app.xml" in names
