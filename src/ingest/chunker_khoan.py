# Bước 6.1: cắt văn bản luật thành chunk THEO CẤU TRÚC: mỗi chunk = 1 khoản (khoản dài thì tách theo nhóm điểm,
# không cắt giữa 1 điểm). Đầu chunk gắn tiêu đề Điều + câu dẫn khoản (nguyên văn) để chunk nào cũng tự đủ nghĩa:
# loại xe / đối tượng (tiêu đề Điều), mức phạt (câu dẫn khoản), hành vi (điểm).
import json
import sys
from dataclasses import asdict

from src.config import PROCESSED_DIR
from src.ingest.chunker import Chunk, block_line
from src.ingest.cleaner import clean_blocks
from src.ingest.loader import load_docx
from src.ingest.structure import DIEU_RE, KHOAN_RE, TaggedBlock, tag_blocks

MAX_CHARS = 1000   # ký tự phần thân (không tính dòng tiêu đề gắn thêm), bằng chunk ký tự cũ để so sánh công bằng


# Khối chỉ là tiêu đề (dòng Chương / Mục / tên Điều): gộp vào khoản đi sau, không đứng riêng thành chunk
def is_heading(b: TaggedBlock) -> bool:
    if b.trich_dan:
        return False
    if b.dieu is None:
        return b.chuong is not None
    return b.khoan is None and bool(DIEU_RE.match(b.text))


# Khối "mở đầu" (tiêu đề hoặc câu dẫn khoản): phải đi chung với ít nhất 1 khối nội dung, không đứng riêng 1 chunk
def is_opening(b: TaggedBlock) -> bool:
    return is_heading(b) or (not b.trich_dan and b.khoan is not None and b.diem is None and bool(KHOAN_RE.match(b.text)))


# Gom khối thành các đơn vị (Điều, khoản) liền nhau; khối tiêu đề đi chung với đơn vị ngay sau nó
def units(blocks: list[TaggedBlock]) -> list[list[TaggedBlock]]:
    out, head = [], []
    for b in blocks:
        if is_heading(b):
            head.append(b)
            continue
        key = (b.dieu, b.khoan)
        if head or not out or (out[-1][-1].dieu, out[-1][-1].khoan) != key:
            out.append(head + [b])
            head = []
        else:
            out[-1].append(b)
    if head:
        out.append(head)
    return out


# Tách 1 đơn vị dài thành các nhóm khối liền nhau, mỗi nhóm <= max_chars (tiêu đề, câu dẫn + 1 khối dài hơn thì vẫn đi chung)
def pack(unit: list[TaggedBlock], max_chars: int) -> list[list[TaggedBlock]]:
    parts, cur, size = [], [], 0
    for b in unit:
        n = len(block_line(b)) + 1
        if size + n > max_chars and any(not is_opening(x) for x in cur):   # nhóm mới có tiêu đề / câu dẫn thì chưa tách
            parts.append(cur)
            cur, size = [], 0
        cur.append(b)
        size += n
    if cur:
        parts.append(cur)
    return parts


# Bảng tra: Điều -> khối tên Điều; (Điều, khoản) -> khối câu dẫn khoản (không tính đoạn trích văn bản khác)
def lookups(blocks: list[TaggedBlock]) -> tuple[dict, dict]:
    titles, leads = {}, {}
    for b in blocks:
        if b.dieu is None or b.trich_dan:
            continue
        if b.khoan is None and DIEU_RE.match(b.text):
            titles.setdefault(b.dieu, b)
        elif b.khoan and KHOAN_RE.match(b.text):
            leads.setdefault((b.dieu, b.khoan), b)
    return titles, leads


# Dòng gắn thêm ở đầu chunk: tên Điều (nếu thân chunk chưa có) + câu dẫn khoản (nếu chunk bắt đầu giữa khoản)
def header_lines(part: list[TaggedBlock], titles: dict, leads: dict) -> list[str]:
    first = next((b for b in part if not is_heading(b)), part[0])
    if first.dieu is None:
        return []
    lines = []
    title = titles.get(first.dieu)
    if title is not None and title not in part:
        lines.append(block_line(title))
    lead = leads.get((first.dieu, first.khoan))
    if lead is not None and lead not in part:
        lines.append(block_line(lead))
    return lines


# Cắt toàn bộ khối thành chunk theo Điều -> khoản -> nhóm điểm, gắn metadata như chunk ký tự
def make_chunks(blocks: list[TaggedBlock], max_chars: int = MAX_CHARS) -> list[Chunk]:
    titles, leads = lookups(blocks)
    chunks = []
    for unit in units(blocks):
        for part in pack(unit, max_chars):
            text = "\n".join(header_lines(part, titles, leads) + [block_line(b) for b in part])
            body = [b for b in part if not is_heading(b)] or part   # tu/den: khối nội dung, không tính dòng tiêu đề
            notes, seen = [], set()
            for b in part:
                for x in b.sua_doi:
                    key = (b.vi_tri, x["loai"], x["can_cu"])
                    if key not in seen:
                        seen.add(key)
                        notes.append({"vi_tri": b.vi_tri, **x})
            chunks.append(Chunk(
                chunk_id=f"k{len(chunks) + 1:04d}", text=text, source=part[0].source,
                dieu=sorted({b.dieu for b in part if b.dieu is not None}),
                tieu_de_dieu={str(b.dieu): b.tieu_de_dieu for b in part if b.dieu is not None},
                tu=body[0].vi_tri, den=body[-1].vi_tri, chuong=body[0].chuong, sua_doi=notes,
                co_trich_dan=any(b.trich_dan for b in part),
                block_index=[part[0].index, part[-1].index], so_ky_tu=len(text)))
    return chunks


# Kiểm tra: mỗi khối nằm đúng 1 chunk theo thứ tự, không đổi chữ, không trộn 2 khoản, thân không quá dài,
# dòng gắn thêm phải là nguyên văn của khối luật
def check(chunks: list[Chunk], blocks: list[TaggedBlock], max_chars: int = MAX_CHARS) -> list[str]:
    problems = []
    lines = {block_line(b) for b in blocks}
    by_index = {b.index: b for b in blocks}
    expected = 0
    for c in chunks:
        first, last = c.block_index
        if first != blocks[expected].index:
            problems.append(f"{c.chunk_id}: bắt đầu ở khối {first}, đáng lẽ {blocks[expected].index} (thiếu / lặp khối)")
        part = [by_index[i] for i in range(first, last + 1)]
        expected += len(part)
        body = "\n".join(block_line(b) for b in part)
        if not c.text.endswith(body):
            problems.append(f"{c.chunk_id}: chữ trong chunk khác nguyên văn các khối")
            continue
        head = c.text[:len(c.text) - len(body)].rstrip("\n")
        if head and any(h not in lines for h in head.split("\n")):
            problems.append(f"{c.chunk_id}: dòng gắn thêm không phải nguyên văn khối luật")
        keys = {(b.dieu, b.khoan) for b in part if not is_heading(b)}
        if len(keys) > 1:
            problems.append(f"{c.chunk_id}: trộn nhiều khoản {sorted(keys, key=str)}")
        if not keys:
            problems.append(f"{c.chunk_id}: chunk chỉ có dòng tiêu đề, không có nội dung")
        if sum(not is_opening(b) for b in part) > 1 and len(body) + 1 > max_chars:
            problems.append(f"{c.chunk_id}: thân dài {len(body)} > {max_chars} ký tự")
    if expected != len(blocks):
        problems.append(f"chunk phủ {expected}/{len(blocks)} khối")
    return problems


# Chạy riêng bước 6.1: cắt, kiểm tra, lưu 03_chunks_khoan.jsonl để xem bằng mắt
def main() -> None:
    cleaned, _ = clean_blocks(load_docx())
    blocks = tag_blocks(cleaned)
    chunks = make_chunks(blocks)
    out = PROCESSED_DIR / "03_chunks_khoan.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    lens = sorted(c.so_ky_tu for c in chunks)
    print(f"Khối vào: {len(blocks)} | Chunk ra: {len(chunks)} (thân tối đa {MAX_CHARS} ký tự, không chồng lấn)")
    print(f"  Độ dài (gồm dòng gắn thêm): nhỏ nhất {lens[0]}, trung vị {lens[len(lens) // 2]}, lớn nhất {lens[-1]}")
    print(f"  Chunk chứa > 1 Điều: {sum(len(c.dieu) > 1 for c in chunks)}")
    print(f"Đã lưu: {out}")
    problems = check(chunks, blocks)
    print(f"\nKiểm tra: {'đạt' if not problems else 'LỖI'}")
    for p in problems:
        print("  !", p)
    print("\nChunk chứa 'không đội “mũ bảo hiểm':")
    for c in chunks:
        if "không đội “mũ bảo hiểm" in c.text:
            print(f"  {c.chunk_id} | {c.tu} -> {c.den}\n    " + c.text[:300].replace("\n", "\n    "))
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
