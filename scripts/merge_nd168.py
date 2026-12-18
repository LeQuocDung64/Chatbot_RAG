# Ghép 2 phần NĐ 168/2024 (Công báo số 75+76 và số 77+78) thành 1 file Word.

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


# Lấy toàn bộ chữ trong 1 khối Word (đoạn hoặc bảng)
def block_text(el) -> str:
    return "".join(t.text or "" for t in el.iter(qn("w:t"))).strip()


# Lấy các khối nội dung trong thân văn bản (bỏ phần cài đặt trang)
def body_blocks(doc) -> list:
    return [el for el in doc.element.body.iterchildren() if el.tag != qn("w:sectPr")]


# Kiểm tra 1 dòng có phải dòng rác của Công báo không (nhãn, số trang, 'Xem tiếp')
def is_junk(text: str) -> bool:
    return any(re.match(p, text) for p in JUNK_PATTERNS)


# Phần 1: bỏ nhãn Công báo ở đầu và dòng '(Xem tiếp ...)' ở cuối
def clean_part1(doc) -> list[str]:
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


# Phần 2: bỏ phần đầu lặp lại, trả về các khối nội dung cần nối
def content_of_part2(doc) -> tuple[list, list[str]]:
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


# Xóa hình vẽ trang trí trong khối copy từ file khác (tránh lỗi tham chiếu ảnh) (RAG chỉ cần chữ)
def strip_drawings(el) -> int:
    count = 0
    for tag in ("w:drawing", "w:pict"):
        for d in list(el.iter(qn(tag))):
            d.getparent().remove(d)
            count += 1
    return count


# Kiểm tra đoạn có dùng đánh số tự động của Word không
def is_auto_numbered(p) -> bool:
    return p._p.pPr is not None and p._p.pPr.find(qn("w:numPr")) is not None


# Đọc số khoản gõ tay ở đầu đoạn ('3. Phạt...' -> 3)
def literal_khoan(text: str) -> int | None:
    m = re.match(r"^(\d+)\.\s", text)
    return int(m.group(1)) if m else None


# Đổi khoản đánh số tự động thành số gõ tay (suy ra từ khoản trước + 1)
def fix_auto_numbering(doc) -> list[str]:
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


# Kiểm tra file kết quả: đủ Điều 1-55 theo thứ tự, không rác, không số tự động, khoản liên tục
def verify(path) -> bool:
    doc = Document(path)
    auto = [p.text.strip()[:60] for p in doc.paragraphs if p.text.strip() and is_auto_numbered(p)]
    paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    dieu = [int(m.group(1)) for p in paras if (m := re.match(r"^Điều\s+(\d+)\.", p))]
    junk = [p for p in paras if is_junk(p)]
    ok_dieu = dieu == list(range(1, EXPECTED_LAST_DIEU + 1))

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


# Lưu .docx giống nhau từng byte mỗi lần chạy (giờ cố định trong file zip)
def save_stable(doc, path) -> None:
    # Ghi ra bộ nhớ, rồi đóng gói lại zip với một mốc giờ cố định (FIXED_TIME).
    buf = io.BytesIO()
    doc.save(buf)
    src = zipfile.ZipFile(buf)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for info in src.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=FIXED_TIME)
            fixed.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(fixed, src.read(info.filename))


# Ghép phần 1 + phần 2 NĐ 168 trong bộ nhớ (dùng chung cho main và kiểm toán)
def build_merged():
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


# Chạy bước 1.1b: ghép, lưu hop-nhat-nd-168.docx, kiểm tra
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
