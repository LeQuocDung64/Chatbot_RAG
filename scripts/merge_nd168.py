"""Ghép 2 phần NĐ 168/2024 (Công báo số 75+76 và số 77+78) thành 1 file Word.

Chạy từ thư mục gốc project:
    python -m scripts.merge_nd168            # tạo data/raw/hop-nhat-nd-168.docx
    python -m scripts.merge_nd168 --force    # ghi đè (MẤT các sửa tay trong file hợp nhất!)

Vì sao dùng script thay vì copy-paste trong Word?
- Làm lại được y hệt bất cứ lúc nào (reproducible).
- Tự kiểm tra kết quả: đủ Điều 1 -> 55, không còn dòng rác của Công báo.
"""
import argparse
import copy
import io
import re
import sys
import zipfile

from docx import Document
from docx.oxml.ns import qn

from src.config import RAW_DIR

P1 = RAW_DIR / "nd-168-2024-p1.docx"   # Công báo số 75 + 76: Điều 1 -> giữa Điều 39
P2 = RAW_DIR / "nd-168-2024-p2.docx"   # Công báo số 77 + 78: giữa Điều 39 -> Điều 55
OUT = RAW_DIR / "hop-nhat-nd-168.docx"

EXPECTED_LAST_DIEU = 55

# Dòng "rác" do Công báo chèn vào khi cắt văn bản thành nhiều số báo
JUNK_PATTERNS = [
    r"^\(Xem tiếp Công báo",
    r"^\(Tiếp theo Công báo",
    r"^VĂN BẢN QUY PHẠM PHÁP LUẬT$",
]


def block_text(el) -> str:
    """Lấy toàn bộ chữ trong 1 khối (đoạn văn hoặc bảng) của file Word."""
    return "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()


def body_blocks(doc) -> list:
    """Các khối nội dung trong thân văn bản (bỏ qua sectPr = cài đặt trang)."""
    return [el for el in doc.element.body.iterchildren() if el.tag != qn("w:sectPr")]


def is_junk(text: str) -> bool:
    return any(re.match(p, text) for p in JUNK_PATTERNS)


def clean_part1(doc) -> list[str]:
    """Phần 1: bỏ nhãn Công báo ở đầu và dòng '(Xem tiếp ...)' ở cuối."""
    removed = []
    blocks = body_blocks(doc)

    # Đầu văn bản: các đoạn đứng trước bảng tiêu đề (CHÍNH PHỦ / Số: ...) là nhãn của Công báo
    for el in blocks:
        if el.tag == qn("w:tbl"):
            break
        removed.append(block_text(el))
        el.getparent().remove(el)

    # Cuối văn bản: đi ngược lên, xóa đoạn trống và dòng rác
    for el in reversed(body_blocks(doc)):
        text = block_text(el)
        if el.tag == qn("w:p") and (text == "" or is_junk(text)):
            removed.append(text)
            el.getparent().remove(el)
        else:
            break
    return [t for t in removed if t]


def content_of_part2(doc) -> tuple[list, list[str]]:
    """Phần 2: bỏ phần đầu (nhãn Công báo, tên văn bản lặp lại, '(Tiếp theo ...)')."""
    blocks = body_blocks(doc)
    start = None
    for i, el in enumerate(blocks[:20]):  # dòng '(Tiếp theo ...)' phải nằm ngay đầu
        if block_text(el).startswith("(Tiếp theo Công báo"):
            start = i + 1
            break
    if start is None:
        sys.exit("Không tìm thấy dòng '(Tiếp theo Công báo ...)' ở đầu phần 2. Kiểm tra lại file.")

    removed = [block_text(el) for el in blocks[:start] if block_text(el)]
    # Bỏ thêm các đoạn trống ngay sau dòng đó
    while start < len(blocks) and block_text(blocks[start]) == "":
        start += 1
    return blocks[start:], removed


def strip_drawings(el) -> int:
    """Xóa hình vẽ (đường kẻ trang trí) trong khối copy từ file khác.

    Hình trong Word tham chiếu tới file ảnh qua 'relationship id' riêng của từng file.
    Copy sang file khác mà giữ nguyên id thì file kết quả bị hỏng, nên bỏ đi
    (với RAG ta chỉ cần chữ).
    """
    count = 0
    for tag in ("w:drawing", "w:pict"):
        for d in list(el.iter(qn(tag))):
            d.getparent().remove(d)
            count += 1
    return count


def is_auto_numbered(p) -> bool:
    """Đoạn dùng đánh số tự động của Word: số chỉ hiện trên màn hình, KHÔNG có trong text."""
    return p._p.pPr is not None and p._p.pPr.find(qn("w:numPr")) is not None


def literal_khoan(text: str) -> int | None:
    """'3. Phạt tiền ...' -> 3. Không tính khoản bổ sung kiểu '8a.' (không làm lệch thứ tự)."""
    m = re.match(r"^(\d+)\.\s", text)
    return int(m.group(1)) if m else None


def fix_auto_numbering(doc) -> list[str]:
    """Đổi khoản đánh số tự động thành số gõ tay, ví dụ khoản 1 Điều 46.

    Suy ra số khoản từ ngữ cảnh: khoản trước đó trong cùng Điều + 1.
    Chỉ sửa khi khoản gõ tay ngay sau xác nhận đúng thứ tự, ngược lại báo để xem tay.
    """
    paras = [p for p in doc.paragraphs if p.text.strip()]
    fixed, dieu, last_k = [], None, 0
    for i, p in enumerate(paras):
        text = p.text.strip()
        if m := re.match(r"^Điều\s+(\d+)\.", text):
            dieu, last_k = int(m.group(1)), 0
            continue
        if text.startswith("“"):          # đoạn trích văn bản khác (Điều 52): bỏ qua
            continue
        if (k := literal_khoan(text)) is not None:
            last_k = k
            continue
        if not is_auto_numbered(p):
            continue

        expected = last_k + 1
        # Tìm khoản gõ tay kế tiếp trong cùng Điều để xác nhận
        nxt = None
        for q in paras[i + 1:]:
            t = q.text.strip()
            if t.startswith("Điều "):
                break
            if (nxt := literal_khoan(t)) is not None:
                break
        if nxt not in (None, expected + 1):
            print(f"  CẢNH BÁO: không chắc số khoản cho đoạn đánh số tự động ở Điều {dieu}: {text[:60]}")
            continue

        p._p.pPr.remove(p._p.pPr.find(qn("w:numPr")))   # tắt đánh số tự động
        p.runs[0].text = f"{expected}. " + p.runs[0].text  # gõ số vào text
        fixed.append(f"Điều {dieu} khoản {expected}")
        last_k = expected
    return fixed


def verify(path) -> bool:
    """Kiểm tra file kết quả: đủ Điều 1 -> 55 theo thứ tự, không còn dòng rác."""
    doc = Document(path)
    auto = [p.text.strip()[:60] for p in doc.paragraphs if p.text.strip() and is_auto_numbered(p)]
    paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    dieu = [int(m.group(1)) for p in paras if (m := re.match(r"^Điều\s+(\d+)\.", p))]
    junk = [p for p in paras if is_junk(p)]
    ok_dieu = dieu == list(range(1, EXPECTED_LAST_DIEU + 1))

    # Khoản trong mỗi Điều phải liên tục 1, 2, 3... (bỏ qua đoạn trích trong ngoặc kép)
    gaps, cur, last_k = [], None, 0
    for p in paras:
        if m := re.match(r"^Điều\s+(\d+)\.", p):
            cur, last_k = int(m.group(1)), 0
        elif cur and not p.startswith("“") and (k := literal_khoan(p)) is not None:
            if k != last_k + 1:
                gaps.append(f"Điều {cur}: khoản {last_k} -> {k}")
            last_k = k

    print(f"Số đoạn văn: {len(paras)}")
    print(f"Các Điều tìm thấy: {len(dieu)} (từ {dieu[0]} đến {dieu[-1]})", "OK" if ok_dieu else "SAI")
    if not ok_dieu:
        missing = sorted(set(range(1, EXPECTED_LAST_DIEU + 1)) - set(dieu))
        print("  Thiếu Điều:", missing)
    print(f"Dòng rác còn sót: {len(junk)}", "OK" if not junk else junk)
    print(f"Đoạn đánh số tự động còn sót: {len(auto)}", "OK" if not auto else auto)
    print(f"Khoản không liên tục: {len(gaps)}", "OK" if not gaps else gaps)

    # In chỗ nối (giữa Điều 39) để kiểm tra bằng mắt
    i = paras.index(next(p for p in paras if p.startswith("Điều 39.")))
    nxt = paras.index(next(p for p in paras if p.startswith("Điều 40.")))
    khoan_39 = [p.split(".")[0] for p in paras[i + 1:nxt] if re.match(r"^\d+\.\s", p)]
    print(f"Các khoản của Điều 39 (chỗ nối nằm ở đây): {khoan_39}")
    return ok_dieu and not junk and not auto and not gaps


FIXED_TIME = (2026, 1, 1, 0, 0, 0)


def save_stable(doc, path) -> None:
    """Lưu .docx sao cho chạy lại nhiều lần ra file GIỐNG NHAU TỪNG BYTE.

    doc.save() ghi giờ hiện tại vào từng mục của file zip -> nội dung y hệt nhưng git vẫn báo
    "đã sửa". Ở đây ghi ra bộ nhớ, rồi đóng gói lại zip với một mốc giờ cố định.
    """
    buf = io.BytesIO()
    doc.save(buf)
    src = zipfile.ZipFile(buf)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for info in src.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME)
            fixed.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(fixed, src.read(info.filename))


def build_merged():
    """Ghép p1 + p2 trong bộ nhớ (chưa lưu). Dùng chung cho main() và script kiểm toán."""
    doc1 = Document(P1)
    doc2 = Document(P2)

    removed1 = clean_part1(doc1)
    blocks2, removed2 = content_of_part2(doc2)

    # Chèn từng khối của phần 2 vào cuối phần 1 (trước sectPr)
    sect_pr = doc1.element.body.find(qn("w:sectPr"))
    drawings = 0
    for el in blocks2:
        new_el = copy.deepcopy(el)
        drawings += strip_drawings(new_el)
        sect_pr.addprevious(new_el)

    fixed = fix_auto_numbering(doc1)
    return doc1, (removed1, removed2, blocks2, drawings, fixed)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="ghi đè file hợp nhất đã có")
    args = parser.parse_args()

    # Bảo vệ: file hợp nhất sẽ được SỬA TAY (Điều 1-18 của NĐ 238), chạy lại script sẽ xóa mất
    if OUT.exists() and not args.force:
        sys.exit(f"{OUT.name} đã tồn tại. Dùng --force nếu thật sự muốn ghi đè (mất các sửa tay).")

    doc1, (removed1, removed2, blocks2, drawings, fixed) = build_merged()
    save_stable(doc1, OUT)

    print(f"Đã bỏ ở phần 1: {removed1}")
    print(f"Đã bỏ ở phần 2: {[t[:60] for t in removed2]}")
    print(f"Đã chép {len(blocks2)} khối từ phần 2 (bỏ {drawings} hình trang trí)")
    print(f"Đã đổi đánh số tự động thành số gõ tay: {fixed}")
    print(f"Đã lưu: {OUT}\n")

    if not verify(OUT):
        sys.exit("Kiểm tra KHÔNG đạt, xem chi tiết ở trên.")
    print("\nKiểm tra đạt.")


if __name__ == "__main__":
    main()
