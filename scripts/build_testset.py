# Bước 5.1: sinh eval/testset.jsonl từ eval/seed.jsonl.
# seed (viết tay): câu hỏi + vị trí luật đúng + nhãn. Điều, khoản, mức phạt do script tra trong bảng luật, không gõ tay.
# Chạy: python -X utf8 -m scripts.build_testset          (thêm --review để in nguyên văn từng vị trí mà soát)
import json
import re
import sys

from src.config import ROOT_DIR, VECTORSTORE_DIR

SEED_FILE = ROOT_DIR / "eval" / "seed.jsonl"
TESTSET_FILE = ROOT_DIR / "eval" / "testset.jsonl"
LAW_TEXT_FILE = VECTORSTORE_DIR / "law_text.json"
LAW_TEXT_OLD_FILE = VECTORSTORE_DIR / "law_text_old.json"

POSITION_RE = re.compile(r"^(?:điểm ([a-zđ]) )?khoản (\d+[a-z]?) Điều (\d+)$")
FINE_RE = re.compile(r"Phạt tiền từ ([\d.]+) đồng đến ([\d.]+) đồng")
TAGS = {"chuan", "van_noi", "viet_tat", "gian_tiep", "khong_dau", "nd238", "thoi_diem", "canh_cao", "de_danh",
        "ngoai_pham_vi", "gan_chu_de"}


# Đọc file JSON Lines: mỗi dòng 1 đối tượng
def read_jsonl(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# "400.000" -> 400000
def to_int(money: str) -> int:
    return int(money.replace(".", ""))


# Câu dẫn của khoản (dòng chứa mức phạt): bản hiện hành lấy dòng đầu của khoản, bản gốc lấy cau_dan của điểm
def lead_line(position: str, khoan: str, old: bool, law: dict, law_old: dict) -> str:
    if old:
        return law_old[position]["cau_dan"][0] if law_old[position]["cau_dan"] else law_old[position]["lines"][0]
    return law[khoan]["lines"][0]


# 1 dòng seed -> 1 dòng testset; vị trí sai / không có trong bảng luật thì báo lỗi ngay
def build_row(i: int, seed: dict, law: dict, law_old: dict) -> dict:
    unknown = set(seed["tags"]) - TAGS
    if unknown:
        raise ValueError(f"Dòng {i}: nhãn lạ {unknown}")
    row = {"id": f"q{i:03d}", "question": seed["question"], "in_scope": seed["position"] is not None,
           "expected_dieu": None, "expected_khoan": None, "expected_diem": None, "expected_fine": None,
           "as_of": "old" if seed.get("old") else "current", "tags": seed["tags"]}
    if not row["in_scope"]:
        return row
    position = seed["position"]
    m = POSITION_RE.match(position)
    table = law_old if seed.get("old") else law
    if not m or position not in table:
        raise ValueError(f"Dòng {i}: không có vị trí '{position}' trong {'law_text_old' if seed.get('old') else 'law_text'}")
    diem, khoan_no, dieu_no = m.groups()
    row["expected_dieu"] = f"Điều {dieu_no}"
    row["expected_khoan"] = f"khoản {khoan_no} Điều {dieu_no}"
    row["expected_diem"] = position if diem else None
    fine = FINE_RE.search(lead_line(position, row["expected_khoan"], seed.get("old", False), law, law_old))
    row["expected_fine"] = [to_int(fine.group(1)), to_int(fine.group(2))] if fine else None   # None: phạt cảnh cáo
    if (row["expected_fine"] is None) != ("canh_cao" in seed["tags"]):
        raise ValueError(f"Dòng {i}: nhãn canh_cao không khớp câu dẫn khoản của '{position}'")
    return row


# In nguyên văn câu dẫn + nội dung từng vị trí để người soát đối chiếu với câu hỏi
def review(rows: list[dict], law: dict, law_old: dict) -> None:
    for r in rows:
        print(f"\n[{r['id']}] {r['question']}  {r['tags']}")
        if not r["in_scope"]:
            print("    -> ngoài phạm vi")
            continue
        pos = r["expected_diem"] or r["expected_khoan"]
        old = r["as_of"] == "old"
        print(f"    -> {pos} ({'bản gốc' if old else 'hiện hành'}), phạt {r['expected_fine']}")
        print("    " + lead_line(pos, r["expected_khoan"], old, law, law_old))
        if r["expected_diem"]:
            print("    " + " ".join((law_old if old else law)[pos]["lines"]))


def main() -> None:
    law = json.loads(LAW_TEXT_FILE.read_text(encoding="utf-8"))
    law_old = json.loads(LAW_TEXT_OLD_FILE.read_text(encoding="utf-8"))
    rows = [build_row(i, s, law, law_old) for i, s in enumerate(read_jsonl(SEED_FILE), start=1)]
    TESTSET_FILE.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    out = sum(not r["in_scope"] for r in rows)
    print(f"Đã ghi {TESTSET_FILE.relative_to(ROOT_DIR)}: {len(rows)} câu, {out} ngoài phạm vi ({out / len(rows):.1%})")
    for tag in sorted(TAGS):
        print(f"  {tag:14} {sum(tag in r['tags'] for r in rows)}")
    if "--review" in sys.argv:
        review(rows, law, law_old)


if __name__ == "__main__":
    main()
