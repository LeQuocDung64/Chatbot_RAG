"""Kiểm toán file hợp nhất: chứng minh KHÔNG có thay đổi nào ngoài chỉ dẫn của NĐ 238.

Chạy từ thư mục gốc project:
    python -m scripts.audit_nd238

Cách làm: dựng lại bản ghép NĐ 168 gốc (chưa sửa) trong bộ nhớ, so từng đoạn với file hợp nhất.
Mỗi đoạn khác biệt phải thuộc đúng 1 trong các loại có căn cứ:
  - nd238_text : nguyên văn nội dung mới lấy từ NĐ 238 (Điều 1-18)
  - phrase     : đoạn cũ + đúng các chỉ dẫn sửa cụm từ của Điều 19 tại vị trí đó
  - repeal     : điểm bị bãi bỏ (khoản 17 Điều 19)
  - deleted    : đoạn cũ bị xóa vì nằm trong phần được NĐ 238 thay thế
Còn lại là "KHÔNG CÓ CĂN CỨ" -> kiểm toán thất bại.

Được bỏ qua khi so sánh (không làm đổi nghĩa): ghi chú nguồn "(Được ... NĐ 238)",
khoảng trắng (dấu cách, NBSP), dạng Unicode (NFC/NFD).
"""
import difflib
import re
import sys
import unicodedata
from collections import Counter

from docx import Document

from scripts.apply_nd238 import (OPS, PHRASE_OPS, QUOTES, REPEALS, SRC, TARGET, clean_quoted,
                                 nonempty, phrase_regex, span_at, split_notes, transform)
from scripts.merge_nd168 import build_merged


def norm(text: str) -> str:
    """Chuẩn hóa những khác biệt KHÔNG mang nghĩa: Unicode, khoảng trắng."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r" ([,;.])", r"\1", text)


def body(text: str) -> str:
    """Bỏ ghi chú nguồn NĐ 238, chỉ giữ câu chữ của luật."""
    return norm(split_notes(norm(text))[0])


def main() -> None:
    base_doc, _ = build_merged()
    base_ps = nonempty(base_doc)
    base = [norm(p.text) for p in base_ps]
    final = [body(p.text) for p in nonempty(Document(TARGET))]
    src = [p.text.strip() for p in Document(SRC).paragraphs if p.text.strip()]

    # 1. Nội dung mới hợp lệ: nguyên văn các đoạn NĐ 238 được trích trong OPS
    allowed = {norm(clean_quoted(src[i])) for op in OPS for i in range(op.content[0], op.content[1] + 1)}

    # 2. Kết quả mong đợi của Điều 19 tại từng đoạn gốc (áp dụng lần lượt mọi chỉ dẫn phủ đoạn đó)
    expected: dict[int, str] = {}
    for op in PHRASE_OPS:
        rx = phrase_regex(op.phrase)
        for dieu, khoan, diem in op.where:
            lo, hi = span_at(base_ps, dieu, khoan, (diem,) if diem else ())
            for i in range(lo, hi):
                if base[i][:1] in QUOTES:
                    continue
                cur = expected.get(i, base[i])
                if rx.search(cur):
                    expected[i] = norm(transform(cur, op))

    # 3. Đoạn gốc được phép biến mất: nằm trong phần NĐ 238 thay thế / bãi bỏ
    deletable: set[int] = set()
    for op in OPS:
        if op.action == "replace":
            lo, hi = span_at(base_ps, op.dieu, op.khoan, op.diem)
            deletable |= set(range(lo, hi))
        elif op.action == "replace_para2":
            lo, _ = span_at(base_ps, op.dieu, op.khoan, op.diem)
            deletable.add(lo + 1)
    repeal_expected: dict[int, str] = {}
    for _, dieu, khoan, diems in REPEALS:
        for d in diems:
            lo, hi = span_at(base_ps, dieu, khoan, (d,))
            repeal_expected[lo] = f"{d})"
            deletable |= set(range(lo + 1, hi))

    # 4. So sánh từng đoạn
    stats, problems, consumed = Counter(), [], set()
    sm = difflib.SequenceMatcher(a=base, b=final, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            stats["không đổi"] += i2 - i1
            continue
        old = range(i1, i2)
        for j in range(j1, j2):
            t = final[j]
            hit = next((i for i in old if i not in consumed and expected.get(i) == t), None)
            rep = next((i for i in old if i not in consumed and repeal_expected.get(i) == t), None)
            if hit is not None:
                stats["phrase (Điều 19)"] += 1
                consumed.add(hit)
            elif rep is not None:
                stats["repeal (bãi bỏ)"] += 1
                consumed.add(rep)
            elif t in allowed:
                stats["nd238_text (Điều 1-18)"] += 1
            else:
                problems.append(f"Đoạn mới KHÔNG CÓ CĂN CỨ: {t[:120]}")
        for i in old:
            if i in consumed:
                continue
            if i in deletable or i in expected or i in repeal_expected:
                stats["deleted (bị NĐ 238 thay)"] += 1
            else:
                problems.append(f"Đoạn gốc bị xóa KHÔNG CÓ CĂN CỨ: {base[i][:120]}")

    # 5. Chiều ngược lại: mọi thay đổi bắt buộc đều đã được thực hiện
    missing_phrase = [base[i][:100] for i in expected if i not in consumed and expected[i] != base[i]]
    missing_text = [t[:100] for t in allowed if t not in set(final)]
    problems += [f"Chưa áp dụng sửa cụm từ: {t}" for t in missing_phrase]
    problems += [f"Thiếu nội dung NĐ 238: {t}" for t in missing_text]

    print(f"Bản gốc: {len(base)} đoạn | File hợp nhất: {len(final)} đoạn\n")
    for k, v in stats.items():
        print(f"  {k:<28} {v}")
    print(f"\nĐoạn sửa cụm từ mong đợi: {len(expected)} | nội dung NĐ 238 cần có: {len(allowed)}")
    if problems:
        print(f"\nKIỂM TOÁN THẤT BẠI: {len(problems)} vấn đề")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print("\nKIỂM TOÁN ĐẠT: mọi khác biệt đều có căn cứ trong NĐ 238, không thiếu chỉ dẫn nào.")


if __name__ == "__main__":
    main()
