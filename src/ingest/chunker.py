"""Bước 1.4: cắt văn bản luật thành chunk THEO SỐ KÝ TỰ (cách A, làm mốc so sánh cho giai đoạn 6).

Chạy thử từ thư mục gốc project:
    python -m src.ingest.chunker

Luồng: loader -> cleaner -> structure (gắn nhãn Điều/khoản/điểm) -> chunker
(chạy lại từ file Word mỗi lần, không đọc file .jsonl cũ, nên không bao giờ dùng nhầm dữ liệu cũ).

Cơ chế:
1. Nối tất cả khối thành 1 chuỗi dài, mỗi khối 1 dòng ("\\n"), nhớ vị trí bắt đầu của từng khối.
2. RecursiveCharacterTextSplitter (LangChain) cắt chuỗi thành các mẩu <= CHUNK_SIZE ký tự:
   ưu tiên cắt ở chỗ xuống dòng (ranh giới khối), không được thì ở dấu cách, cuối cùng mới cắt giữa từ.
   Mẩu sau lặp lại ~CHUNK_OVERLAP ký tự cuối của mẩu trước, để câu bị cắt vẫn còn ngữ cảnh.
3. Từ vị trí của chunk (start_index) tìm lại các khối nằm trong nó -> gom metadata:
   các Điều liên quan, từ vị trí nào đến vị trí nào, nguồn sửa đổi.

Điểm bị bãi bỏ (text chỉ còn "d)"): thêm "[đã bãi bỏ]" lấy từ metadata, để Gemini không hiểu nhầm
là điểm rỗng. Đây là trạng thái pháp lý đúng theo khoản 17 Điều 19 NĐ 238, không phải câu chữ mới.
"""
import bisect
import json
import sys
from dataclasses import asdict, dataclass, field

from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.config import PROCESSED_DIR
from src.ingest.cleaner import clean_blocks
from src.ingest.loader import load_docx
from src.ingest.structure import TaggedBlock, tag_blocks

CHUNK_SIZE = 1000      # ký tự; ~1 khoản dài hoặc 3-5 điểm ngắn
CHUNK_OVERLAP = 150    # ký tự lặp lại giữa 2 chunk liền nhau
REPEALED_MARK = " [đã bãi bỏ]"


@dataclass
class Chunk:
    chunk_id: str
    text: str
    source: str
    dieu: list                 # các Điều có mặt trong chunk, ví dụ [6] hoặc [6, 7]
    tieu_de_dieu: dict         # {"6": "Xử phạt người điều khiển xe ô tô..."}
    tu: str                    # vị trí khối đầu, ví dụ "điểm a khoản 2 Điều 6"
    den: str                   # vị trí khối cuối
    chuong: str | None
    sua_doi: list = field(default_factory=list)   # [{"vi_tri", "loai", "can_cu"}]
    co_trich_dan: bool = False                    # có đoạn trích dẫn văn bản khác (Điều 52)
    block_index: list = field(default_factory=list)  # [index khối đầu, index khối cuối] để truy ngược
    so_ky_tu: int = 0


def block_line(b: TaggedBlock) -> str:
    if any(n["loai"] == "bai_bo" for n in b.sua_doi):
        return b.text + REPEALED_MARK
    return b.text


def build_text(blocks: list[TaggedBlock]) -> tuple[str, list[int]]:
    """Nối các khối thành 1 chuỗi, trả về chuỗi và vị trí bắt đầu của từng khối."""
    starts, pos, lines = [], 0, []
    for b in blocks:
        line = block_line(b)
        starts.append(pos)
        lines.append(line)
        pos += len(line) + 1          # +1 cho "\n"
    return "\n".join(lines), starts


def make_chunks(blocks: list[TaggedBlock], size=CHUNK_SIZE, overlap=CHUNK_OVERLAP) -> list[Chunk]:
    full, starts = build_text(blocks)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size, chunk_overlap=overlap,
        separators=["\n", " ", ""],      # xuống dòng (ranh giới khối) > dấu cách > giữa từ
        add_start_index=True)            # ghi lại vị trí bắt đầu của chunk trong chuỗi gốc
    docs = splitter.create_documents([full])

    chunks = []
    for n, d in enumerate(docs, 1):
        s = d.metadata["start_index"]
        e = s + len(d.page_content)
        # Khối đầu: khối cuối cùng bắt đầu <= s; khối cuối: khối cuối cùng bắt đầu < e
        first = bisect.bisect_right(starts, s) - 1
        last = bisect.bisect_left(starts, e) - 1
        inside = blocks[first:last + 1]

        dieu = sorted({b.dieu for b in inside if b.dieu is not None})
        titles = {str(b.dieu): b.tieu_de_dieu for b in inside if b.dieu is not None}
        notes, seen = [], set()
        for b in inside:
            for x in b.sua_doi:
                key = (b.vi_tri, x["loai"], x["can_cu"])
                if key not in seen:
                    seen.add(key)
                    notes.append({"vi_tri": b.vi_tri, **x})

        chunks.append(Chunk(
            chunk_id=f"c{n:04d}", text=d.page_content, source=inside[0].source,
            dieu=dieu, tieu_de_dieu=titles, tu=inside[0].vi_tri, den=inside[-1].vi_tri,
            chuong=inside[0].chuong, sua_doi=notes,
            co_trich_dan=any(b.trich_dan for b in inside),
            block_index=[inside[0].index, inside[-1].index], so_ky_tu=len(d.page_content)))
    return chunks


def check(chunks: list[Chunk], blocks: list[TaggedBlock], size: int) -> list[str]:
    """Kiểm tra: không chunk nào quá dài, mọi ký tự của văn bản đều nằm trong ít nhất 1 chunk."""
    problems = []
    full, _ = build_text(blocks)
    too_long = [c.chunk_id for c in chunks if c.so_ky_tu > size]
    if too_long:
        problems.append(f"Chunk dài quá {size} ký tự: {too_long[:5]}")

    covered = bytearray(len(full))
    pos = 0
    for c in chunks:
        s = full.find(c.text, max(0, pos - size))   # tìm lại đúng chỗ của chunk trong chuỗi gốc
        if s < 0:
            problems.append(f"{c.chunk_id}: không tìm thấy trong văn bản gốc (chunk bị đổi chữ?)")
            continue
        covered[s:s + len(c.text)] = b"\x01" * len(c.text)
        pos = s + len(c.text)
    missing = [i for i, ch in enumerate(full) if not covered[i] and not ch.isspace()]
    if missing:
        problems.append(f"{len(missing)} ký tự không nằm trong chunk nào, ví dụ: {full[missing[0]:missing[0] + 60]!r}")
    return problems


def main() -> None:
    cleaned, _ = clean_blocks(load_docx())
    blocks = tag_blocks(cleaned)
    chunks = make_chunks(blocks)

    out = PROCESSED_DIR / "03_chunks.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")

    lens = [c.so_ky_tu for c in chunks]
    multi = [c for c in chunks if len(c.dieu) > 1]
    long_blocks = [b for b in blocks if len(block_line(b)) > CHUNK_SIZE]
    print(f"Khối vào: {len(blocks)} | Điều nhận ra: {len({b.dieu for b in blocks if b.dieu})}")
    print(f"Chunk ra: {len(chunks)} (size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})")
    print(f"  Độ dài ký tự: nhỏ nhất {min(lens)}, trung bình {sum(lens) // len(lens)}, lớn nhất {max(lens)}")
    print(f"  Chunk chứa > 1 Điều: {len(multi)}  (nhược điểm của cắt theo ký tự)")
    print(f"  Khối dài hơn {CHUNK_SIZE} ký tự, buộc cắt giữa khối: {len(long_blocks)}")
    print(f"  Chunk có nguồn sửa đổi NĐ 238: {sum(bool(c.sua_doi) for c in chunks)}")
    print(f"Đã lưu: {out}")

    problems = check(chunks, blocks, CHUNK_SIZE)
    print(f"\nKiểm tra: {'đạt' if not problems else 'LỖI'}")
    for p in problems:
        print("  !", p)

    # Ví dụ cho câu hỏi mẫu của project: "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"
    print("\nChunk chứa 'không đội mũ bảo hiểm':")
    for c in chunks:
        if "không đội “mũ bảo hiểm" in c.text or "không đội mũ bảo hiểm" in c.text:
            print(f"  {c.chunk_id} | {c.tu} -> {c.den} | Điều {c.dieu}")
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
