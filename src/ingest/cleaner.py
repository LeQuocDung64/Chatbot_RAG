# Bước 1.3: làm sạch các khối văn bản do loader đọc ra.
# KHÔNG đổi chữ nào của luật. Hàm `check_same_words` tự kiểm chứng điều này cho từng khối:
# bỏ hết khoảng trắng, (text sạch + ghi chú đã tách) phải trùng với (text gốc dạng NFC).

import json
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass, field

from src.config import PROCESSED_DIR
from src.ingest.loader import Block, load_docx

# Ghi chú do scripts/apply_nd238.py gắn vào. Ví dụ:
#   (Được sửa đổi, bổ sung bởi khoản 6 Điều 19 Nghị định số 238/2026/NĐ-CP)
#   (Được bổ sung bởi khoản 1 Điều 2 Nghị định số 238/2026/NĐ-CP)
#   (Được bãi bỏ bởi khoản 17 Điều 19 Nghị định số 238/2026/NĐ-CP)
NOTE_RE = re.compile(
    r"\s*\(Được (?P<loai>sửa đổi, bổ sung|bổ sung|bãi bỏ) bởi "
    r"(?P<can_cu>[^()]*?Nghị định số \d+/\d{4}/NĐ-CP)\)")

# Loại sửa đổi -> mã ngắn, dễ dùng trong code và metadata
LOAI = {"sửa đổi, bổ sung": "sua_doi", "bổ sung": "bo_sung", "bãi bỏ": "bai_bo"}


# Dữ liệu 1 khối đã làm sạch: chữ sạch + danh sách ghi chú sửa đổi (sua_doi)
@dataclass
class CleanBlock:
    index: int                 # giữ index của loader, để truy ngược về khối gốc
    text: str                  # câu chữ luật đã sạch
    source: str
    sua_doi: list = field(default_factory=list) 


# Chuẩn hóa chữ: Unicode NFC, NBSP/tab/xuống dòng -> dấu cách, gộp khoảng trắng
def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


# Tách ghi chú '(Được sửa đổi... bởi NĐ ...)' ra khỏi chữ, trả về (chữ, danh sách ghi chú)
def split_notes(text: str) -> tuple[str, list[dict]]:
    notes = [{"loai": LOAI[m["loai"]], "can_cu": m["can_cu"]} for m in NOTE_RE.finditer(text)]
    return NOTE_RE.sub("", text).strip(), notes


# Bỏ hết khoảng trắng để so sánh chữ, không quan tâm dấu cách
def squash(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text))


# Kiểm chứng làm sạch không đổi chữ nào: chữ gốc = chữ sạch + ghi chú (bỏ khoảng trắng)
def check_same_words(raw: str, text: str, notes: list[dict]) -> bool:
    rebuilt = "".join(f"(Được {k} bởi {n['can_cu']})"
                      for n in notes
                      for k, v in LOAI.items() if v == n["loai"])
    return squash(text + rebuilt) == squash(raw)


# Bỏ ghi chú trùng lặp, giữ nguyên thứ tự
def unique(notes: list[dict]) -> list[dict]:
    """Bỏ ghi chú trùng (1 điểm bị cùng 1 khoản sửa 2 chỗ), giữ thứ tự."""
    seen, out = set(), []
    for n in notes:
        key = (n["loai"], n["can_cu"])
        if key not in seen:
            seen.add(key)
            out.append(n)
    return out


# Làm sạch toàn bộ khối: bỏ bảng, chuẩn hóa, tách ghi chú, kiểm chứng; trả về (khối sạch, thống kê)
def clean_blocks(blocks: list[Block]) -> tuple[list[CleanBlock], dict]:
    out, stats = [], {"bảng bị bỏ": 0, "khối đổi sang NFC": 0, "khối có NBSP/tab/xuống dòng": 0,
                      "khối có ghi chú": 0, "ghi chú đã tách": 0, "đổi chữ": []}
    for b in blocks:
        if b.kind == "table":        
            stats["bảng bị bỏ"] += 1
            continue
        stats["khối đổi sang NFC"] += unicodedata.normalize("NFC", b.text) != b.text
        stats["khối có NBSP/tab/xuống dòng"] += bool(re.search(r"[\xa0\t\n]", b.text))

        text, notes = split_notes(normalize(b.text))
        if not check_same_words(b.text, text, notes):    # kiểm chứng TRƯỚC khi bỏ trùng
            stats["đổi chữ"].append(b.index)
        if notes:
            stats["khối có ghi chú"] += 1
            stats["ghi chú đã tách"] += len(notes)
        out.append(CleanBlock(b.index, text, b.source, unique(notes)))
    return out, stats


# Chạy bước 1.3: làm sạch, in thống kê, lưu data/processed/02_cleaned.jsonl
def main() -> None:
    raw = load_docx()
    cleaned, stats = clean_blocks(raw)

    # Tự kiểm chứng: không khối nào bị đổi chữ (đã kiểm trong clean_blocks)
    bad_index = set(stats.pop("đổi chữ"))
    bad = [c for c in cleaned if c.index in bad_index]
    leftover = [c for c in cleaned if "Được" in c.text and "NĐ-CP)" in c.text]
    empty = [c for c in cleaned if not c.text]

    out = PROCESSED_DIR / "02_cleaned.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for c in cleaned:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")

    print(f"Vào: {len(raw)} khối -> Ra: {len(cleaned)} khối")
    for k, v in stats.items():
        print(f"  {k:<28} {v}")
    print(f"Đã lưu: {out}\n")

    print(f"Khối bị đổi chữ (phải = 0):        {len(bad)}")
    print(f"Ghi chú còn sót trong text (= 0):  {len(leftover)}")
    print(f"Khối rỗng sau khi làm sạch (= 0):  {len(empty)}")
    for c in (bad + leftover + empty)[:5]:
        print("  !", c.index, c.text[:100])

    print("\nVí dụ:")
    for c in (next(c for c in cleaned if any(n["loai"] == "sua_doi" for n in c.sua_doi)),
              next(c for c in cleaned if any(n["loai"] == "bai_bo" for n in c.sua_doi))):
        print(f"  [{c.index}] text   : {c.text[:100]}")
        print(f"  [{c.index}] sua_doi: {c.sua_doi}")

    if bad or leftover or empty:
        print("\nLÀM SẠCH THẤT BẠI")
        sys.exit(1)
    print("\nLàm sạch đạt: chỉ đổi ký tự, không đổi chữ luật.")


if __name__ == "__main__":
    main()
