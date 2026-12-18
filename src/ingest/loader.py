# Bước 1.2: đọc file .docx luật ra danh sách khối văn bản (đoạn / bảng) theo đúng thứ tự.
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from src.config import PROCESSED_DIR, RAW_DIR

# File luật duy nhất đưa vào RAG (xem data/SOURCES.md)
SOURCE_DOCX = RAW_DIR / "hop-nhat-nd-168.docx"
SOURCE_NAME = "Nghị định 168/2024/NĐ-CP (hợp nhất sửa đổi của Nghị định 238/2026/NĐ-CP)"


# Dữ liệu 1 khối đọc từ Word: số thứ tự, loại (đoạn/bảng), chữ gốc, tên văn bản
@dataclass
class Block:
    index: int    # thứ tự trong file (0, 1, 2...), dùng để truy ngược khi có lỗi
    kind: str     # "para" (đoạn văn) hoặc "table" (bảng)
    text: str     # chữ GỐC, chưa làm sạch
    source: str   # tên văn bản, sau này dùng để trích dẫn


# Lấy chữ của 1 đoạn Word, chỉ đọc trong các run <w:r> (tab, xuống dòng giữ nguyên)
def paragraph_text(p_el) -> str:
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


# Lấy chữ của 1 bảng Word: các ô nối bằng ' | ', mỗi hàng 1 dòng
def table_text(tbl_el) -> str:
    rows = []
    for tr in tbl_el.iter(qn("w:tr")):
        cells = []
        for tc in tr.iter(qn("w:tc")):
            cell = "\n".join(paragraph_text(p) for p in tc.iter(qn("w:p")))
            cells.append(cell.strip())
        rows.append(" | ".join(cells))
    return "\n".join(rows)


# Đọc file .docx thành danh sách khối (đoạn/bảng) đúng thứ tự, bỏ khối rỗng, không sửa chữ
def load_docx(path: Path = SOURCE_DOCX, source: str = SOURCE_NAME) -> list[Block]:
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


# Ghi danh sách khối ra file .jsonl (mỗi dòng 1 khối dạng JSON)
def save_jsonl(blocks: list[Block], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for b in blocks:
            f.write(json.dumps(asdict(b), ensure_ascii=False) + "\n")


# Chạy bước 1.2: đọc file luật, in thống kê, lưu data/processed/01_loaded.jsonl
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
