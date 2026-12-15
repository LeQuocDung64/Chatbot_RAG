"""Bước 1.2: đọc file .docx luật ra danh sách khối văn bản (đoạn / bảng) theo đúng thứ tự.

Chạy thử từ thư mục gốc project:
    python -m src.ingest.loader

Nguyên tắc:
- Loader CHỈ ĐỌC, không sửa chữ nào (kể cả NBSP, khoảng trắng thừa, dạng Unicode).
  Việc chuẩn hóa là của bước 1.3 (cleaner), để mỗi bước làm đúng 1 việc, lỗi dễ truy.
- Giữ nguyên thứ tự xuất hiện trong file. Bảng (tiêu đề "CHÍNH PHỦ / CỘNG HÒA...", chữ ký)
  vẫn được đọc nhưng đánh dấu kind="table" để cleaner quyết định bỏ hay giữ.
- Đoạn rỗng bị bỏ qua vì không mang nội dung.

Vì sao không dùng PDF: PDF trên vanban.chinhphu.vn là bản scan (không có lớp chữ),
còn bản Word của Công báo là văn bản gốc, đọc ra chữ chính xác 100%, không cần OCR.
"""
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from src.config import PROCESSED_DIR, RAW_DIR

# File luật duy nhất đưa vào RAG (xem data/SOURCES.md)
SOURCE_DOCX = RAW_DIR / "hop-nhat-nd-168.docx"
SOURCE_NAME = "Nghị định 168/2024/NĐ-CP (hợp nhất sửa đổi của Nghị định 238/2026/NĐ-CP)"


@dataclass
class Block:
    """1 khối văn bản đọc từ file Word."""
    index: int    # thứ tự trong file (0, 1, 2...), dùng để truy ngược khi có lỗi
    kind: str     # "para" (đoạn văn) hoặc "table" (bảng)
    text: str     # chữ GỐC, chưa làm sạch
    source: str   # tên văn bản, sau này dùng để trích dẫn


def paragraph_text(p_el) -> str:
    """Lấy chữ của 1 đoạn: ghép các <w:t>, đổi <w:tab> thành tab, <w:br> thành xuống dòng.

    CHỈ đọc bên trong các run <w:r>. Trong <w:pPr> cũng có thẻ <w:tab>, nhưng đó là
    khai báo VỊ TRÍ điểm dừng tab (như thước kẻ của Word), không phải ký tự tab trong chữ.
    """
    parts = []
    for run in p_el.iter(qn("w:r")):          # iter() đi cả vào <w:hyperlink> chứa run
        for el in run.iterchildren():
            if el.tag == qn("w:t"):
                parts.append(el.text or "")
            elif el.tag == qn("w:tab"):
                parts.append("\t")
            elif el.tag in (qn("w:br"), qn("w:cr")):
                parts.append("\n")
    return "".join(parts)


def table_text(tbl_el) -> str:
    """Lấy chữ của 1 bảng: mỗi hàng 1 dòng, các ô cách nhau bởi ' | '."""
    rows = []
    for tr in tbl_el.iter(qn("w:tr")):
        cells = []
        for tc in tr.iter(qn("w:tc")):
            cell = "\n".join(paragraph_text(p) for p in tc.iter(qn("w:p")))
            cells.append(cell.strip())
        rows.append(" | ".join(cells))
    return "\n".join(rows)


def load_docx(path: Path = SOURCE_DOCX, source: str = SOURCE_NAME) -> list[Block]:
    """Đọc file .docx, trả về danh sách Block theo đúng thứ tự trong file."""
    if not path.exists():
        raise FileNotFoundError(
            f"Không thấy {path}. Tạo lại bằng: python -m scripts.merge_nd168 --force "
            f"rồi python -m scripts.apply_nd238")

    body = Document(path).element.body
    blocks: list[Block] = []
    # Duyệt trực tiếp các phần tử con của <w:body> để giữ đúng thứ tự đoạn xen kẽ bảng
    # (doc.paragraphs và doc.tables tách riêng 2 danh sách, sẽ mất thứ tự).
    for el in body.iterchildren():
        if el.tag == qn("w:p"):
            kind, text = "para", paragraph_text(el)
        elif el.tag == qn("w:tbl"):
            kind, text = "table", table_text(el)
        else:
            continue  # w:sectPr (cài đặt trang), không phải nội dung
        if text.strip():
            blocks.append(Block(len(blocks), kind, text, source))
    return blocks


def save_jsonl(blocks: list[Block], path: Path) -> None:
    """Lưu ra .jsonl (mỗi dòng 1 JSON) để mở bằng VS Code xem bằng mắt."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for b in blocks:
            f.write(json.dumps(asdict(b), ensure_ascii=False) + "\n")


def main() -> None:
    blocks = load_docx()
    out = PROCESSED_DIR / "01_loaded.jsonl"
    save_jsonl(blocks, out)

    paras = [b for b in blocks if b.kind == "para"]
    tables = [b for b in blocks if b.kind == "table"]
    chars = sum(len(b.text) for b in blocks)
    print(f"Đã đọc: {SOURCE_DOCX.name}")
    print(f"Số khối: {len(blocks)} ({len(paras)} đoạn, {len(tables)} bảng), {chars:,} ký tự")
    print(f"Đã lưu: {out}\n")

    # Vài số liệu để soát nhanh (loader không sửa, chỉ ĐẾM để cleaner biết cần làm gì)
    dieu = [b for b in paras if b.text.lstrip().startswith("Điều ")]
    print(f"Đoạn bắt đầu bằng 'Điều ': {len(dieu)}")
    nbsp = sum("\xa0" in b.text for b in blocks)
    breaks = sum(("\t" in b.text) or ("\n" in b.text) for b in blocks)
    print(f"Khối có NBSP (\\xa0): {nbsp}  -> bước 1.3 xử lý")
    print(f"Khối có tab/xuống dòng: {breaks}")

    print("\n3 khối đầu:")
    for b in blocks[:3]:
        print(f"  [{b.index}] {b.kind:<5} {b.text[:90]!r}")
    print("3 khối cuối:")
    for b in blocks[-3:]:
        print(f"  [{b.index}] {b.kind:<5} {b.text[:90]!r}")


if __name__ == "__main__":
    main()
