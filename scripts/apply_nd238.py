"""Áp dụng sửa đổi của NĐ 238/2026 (Điều 1 -> 19) vào file hợp nhất NĐ 168/2024.

- Điều 1-18: thay / bổ sung nguyên điểm, khoản, Điều      -> danh sách OPS
- Điều 19 khoản 1-16: bổ sung / thay thế / bỏ CỤM TỪ      -> danh sách PHRASE_OPS
- Điều 19 khoản 17: bãi bỏ điểm d, đ, e, g khoản 17 Điều 32 -> REPEALS

Chạy từ thư mục gốc project:
    python -m scripts.apply_nd238                     # sửa trực tiếp data/raw/hop-nhat-nd-168.docx
    python -m scripts.apply_nd238 --out duong/dan.docx # chạy thử, ghi ra file khác

Làm lại từ đầu (ví dụ khi sửa danh sách OPS bên dưới):
    python -m scripts.merge_nd168 --force
    python -m scripts.apply_nd238

Ý tưởng:
- Mỗi chỉ dẫn sửa đổi trong NĐ 238 được viết thành 1 dòng `Op` (vị trí đích + thao tác).
  Viết tay danh sách này (41 dòng) dễ soát hơn nhiều so với viết parser hiểu câu chữ pháp lý.
- Nội dung mới được LẤY TỪ FILE NĐ 238 theo chỉ số đoạn, không gõ lại -> không sai chính tả.
- Mỗi thao tác đều tự kiểm tra: đúng nhãn (điểm i thay bằng điểm i...), đúng vị trí, rồi in báo cáo.
"""
import argparse
import copy
import re
import sys
import unicodedata
from dataclasses import dataclass, field

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from scripts.merge_nd168 import save_stable, verify
from src.config import RAW_DIR

SRC = RAW_DIR / "nd-238-2026.docx"
TARGET = RAW_DIR / "hop-nhat-nd-168.docx"
NOTE_MARK = "Nghị định số 238/2026/NĐ-CP"


@dataclass
class Op:
    src: str                  # vị trí chỉ dẫn trong NĐ 238 (dùng để ghi chú nguồn)
    action: str               # replace | insert_after | insert_before | replace_para2
    dieu: int                 # Điều đích trong NĐ 168
    khoan: str | None         # khoản đích (None = cả Điều)
    diem: tuple = ()          # điểm đích, có thể nhiều điểm liền nhau; () = cả khoản
    content: tuple = (0, 0)   # (đoạn đầu, đoạn cuối) của nội dung mới trong NĐ 238
    new: str | None = None    # nhãn của phần được BỔ SUNG (để kiểm tra), ví dụ "8a", "n"


# Chỉ số đoạn = vị trí trong danh sách các đoạn KHÔNG rỗng của nd-238-2026.docx
OPS = [
    Op("khoản 1 Điều 1", "replace", 3, "3", ("i",), (15, 15)),
    Op("khoản 2 Điều 1", "replace", 3, "3", ("l",), (17, 17)),
    Op("khoản 1 Điều 2", "insert_before", 6, "1", (), (20, 20), new="1a"),
    Op("khoản 2 Điều 2", "replace", 6, "3", ("m",), (22, 22)),
    Op("Điều 3", "replace", 13, "8", ("b",), (24, 24)),
    Op("Điều 4", "replace", 14, "3", ("b",), (26, 26)),
    Op("Điều 5", "replace", 17, "2", ("a",), (28, 28)),
    Op("Điều 6", "replace", 18, "4", ("a",), (30, 30)),
    Op("điểm a khoản 1 Điều 7", "replace", 20, "5", ("đ",), (34, 34)),
    Op("điểm b khoản 1 Điều 7", "replace", 20, "5", ("g",), (36, 36)),
    Op("điểm c khoản 1 Điều 7", "replace", 20, "5", ("l", "m"), (38, 39)),
    Op("điểm d khoản 1 Điều 7", "insert_after", 20, "5", ("m",), (41, 41), new="n"),
    Op("khoản 2 Điều 7", "replace", 20, "6", ("đ",), (43, 43)),
    Op("khoản 3 Điều 7", "insert_after", 20, "8", (), (45, 45), new="8a"),
    Op("khoản 4 Điều 7", "replace", 20, "10", ("c",), (47, 47)),
    Op("khoản 1 Điều 8", "replace", 21, "2", ("b",), (50, 50)),
    Op("khoản 2 Điều 8", "replace", 21, "3", ("b",), (52, 52)),
    Op("khoản 3 Điều 8", "replace", 21, "5", ("c",), (54, 54)),
    Op("điểm a khoản 4 Điều 8", "replace", 21, "8", ("d", "đ"), (57, 58)),
    Op("điểm b khoản 4 Điều 8", "insert_after", 21, "8", ("đ",), (60, 60), new="e"),
    Op("điểm a khoản 1 Điều 9", "replace", 26, "7", ("e",), (64, 64)),
    Op("điểm b khoản 1 Điều 9", "insert_after", 26, "7", ("i",), (66, 67), new="k"),
    Op("khoản 2 Điều 9", "insert_after", 26, "8", ("c",), (69, 69), new="d"),
    Op("khoản 3 Điều 9", "replace", 26, "13", ("c", "d"), (71, 72)),
    Op("khoản 1 Điều 10", "insert_after", 29, "3", (), (75, 77), new="3a"),
    Op("khoản 2 Điều 10", "replace", 29, "4", (), (79, 79)),
    Op("khoản 1 Điều 11", "insert_after", 32, "9", (), (82, 84), new="9a"),
    Op("khoản 2 Điều 11", "insert_after", 32, "11", ("đ",), (86, 86), new="e"),
    Op("khoản 3 Điều 11", "insert_after", 32, "13", ("đ",), (88, 88), new="e"),
    Op("khoản 4 Điều 11", "replace", 32, "19", ("l",), (90, 90)),
    Op("khoản 5 Điều 11", "replace", 32, "21", ("c",), (92, 92)),
    Op("khoản 1 Điều 12", "replace", 41, "2", ("d",), (95, 95)),
    Op("khoản 2 Điều 12", "insert_after", 41, "4", ("k",), (97, 97), new="k1"),
    Op("khoản 3 Điều 12", "replace", 41, "5", (), (99, 101)),
    Op("Điều 13", "replace", 42, None, (), (103, 115)),
    Op("Điều 14", "replace", 43, None, (), (117, 156)),
    Op("Điều 15", "replace", 44, None, (), (158, 173)),
    Op("Điều 16", "replace", 46, "2", (), (175, 175)),
    Op("khoản 1 Điều 17", "replace", 50, "1", ("đ",), (178, 178)),
    Op("khoản 2 Điều 17", "replace_para2", 50, "3", ("a",), (180, 180)),
    Op("Điều 18", "insert_after", 53, "2", (), (182, 183), new="3"),
]


@dataclass
class PhraseOp:
    """1 chỉ dẫn sửa CỤM TỪ của Điều 19, áp dụng tại đúng các vị trí `where`.

    kind: after (bổ sung vào sau) | before (bổ sung vào trước) | replace (thay thế) | delete (bỏ)
    where: danh sách (Điều, khoản, điểm); khoản/điểm = None nghĩa là cả Điều/cả khoản.
    """
    src: str
    kind: str
    phrase: str
    where: list
    text: str = ""
    allow_many: bool = False   # cho phép cụm từ xuất hiện nhiều lần tại 1 vị trí (chỉ replace/delete)
    hits: list = field(default_factory=list)


PHRASE_OPS = [
    PhraseOp("khoản 1 Điều 19", "after", "xe được kéo khi kéo nhau",
             [(6, "3", "h")],
             ", trừ hành vi vi phạm quy định tại điểm b khoản 3a Điều 29 của Nghị định này"),
    PhraseOp("khoản 2 Điều 19", "after", "chỉ được phép chuyển sang một làn đường liền kề",
             [(6, "2", "a"), (6, "5", "g"), (7, "1", "e"), (8, "6", "h")],
             "hoặc chuyển làn đường không bảo đảm khoảng cách an toàn với xe phía trước, "
             "xe phía sau, xe hai bên"),
    PhraseOp("khoản 3 Điều 19", "after", "đối với loại phương tiện đang điều khiển",
             [(6, "5", "i"), (7, "6", "b"), (8, "6", "d")],
             "hoặc có quy định cấm của cấp có thẩm quyền đối với loại phương tiện đang điều khiển"),
    PhraseOp("khoản 4 Điều 19", "after", "làn dừng xe khẩn cấp",
             [(6, "7", "c"), (8, "6", "b")],
             "hoặc dải dừng xe khẩn cấp"),
    PhraseOp("khoản 5 Điều 19", "before", "điểm đ",
             [(14, "6", "a")],
             "khoản 1; điểm d,"),
    PhraseOp("khoản 6 Điều 19", "after", "xe ô tô kinh doanh vận tải",
             [(20, "6", "d"), (21, "5", "b")],
             ", xe vận tải nội bộ"),
    PhraseOp("khoản 7 Điều 19", "after", "điểm h",
             [(26, "11", None)],
             ", điểm l"),
    PhraseOp("khoản 8 Điều 19", "before", "Điều 29",
             [(47, "3", "h")],
             "Điều 20 (điểm l khoản 5, điểm đ khoản 6), Điều 21 (điểm b khoản 3, điểm c khoản 5),"),
    PhraseOp("khoản 8 Điều 19", "after", "điểm n khoản 7",
             [(47, "3", "h")],
             "; khoản 9a"),
    PhraseOp("khoản 9 Điều 19", "after", "khoản 2",
             [(53, "1", None)],
             ", khoản 3, khoản 4"),
    PhraseOp("khoản 10 Điều 19", "replace",
             "chở người trên nóc xe; để người đu bám ở cửa xe, bên ngoài thành xe khi xe đang chạy",
             [(6, "5", "p")],
             "để người nằm, ngồi, đu bám bên ngoài xe khi xe đang chạy"),
    PhraseOp("khoản 11 Điều 19", "replace", "giấy chứng nhận kiểm định",
             [(3, "3", "q"), (3, "3", "r"),
              (13, "3", "d"), (13, "4", "b"),
              (18, "3", "c"),
              (21, "2", "a"), (21, "2", "d"), (21, "5", "a"), (21, "5", "d"), (21, "6", "a"),
              (21, "6", "b"), (21, "7", "a"), (21, "7", "b"), (21, "8", "a"), (21, "8", "b"),
              (26, "1", "a"), (26, "3", None), (26, "5", None),
              (32, "1", "b"), (32, "11", "d"), (32, "14", "h"), (32, "18", "c"), (32, "18", "d"),
              (32, "19", "đ"), (32, "19", "g"), (32, "20", None),
              (40, "4", "a"),
              (48, "3", None)],
             "chứng nhận kiểm định", allow_many=True),
    PhraseOp("khoản 12 Điều 19", "delete",
             "giấy chứng nhận kiểm định an toàn kỹ thuật và bảo vệ môi trường",
             [(32, "7", "b"), (32, "7", "d")], allow_many=True),
    PhraseOp("khoản 12 Điều 19", "delete", "điểm e, điểm g khoản 7;",
             [(32, "18", "đ")]),
    PhraseOp("khoản 13 Điều 19", "delete", "tại nơi phát hiện vi phạm",
             [(47, "5", "c")]),
    PhraseOp("khoản 14 Điều 19", "delete", "Điểm g khoản 5;",
             [(48, "1", "a")]),
    PhraseOp("khoản 15 Điều 19", "delete", "điểm m khoản 3 Điều 6,",
             [(53, "2", None)]),
    PhraseOp("khoản 16 Điều 19", "delete", "trực thuộc trung ương",
             [(55, None, None)]),
]

# Điều 19 khoản 17: "Bãi bỏ điểm d, điểm đ, điểm e, điểm g khoản 17 Điều 32"
# Giữ lại nhãn điểm (để thứ tự a, b, c... không bị hổng) và ghi rõ đã bị bãi bỏ.
REPEALS = [("khoản 17 Điều 19", 32, "17", ("d", "đ", "e", "g"))]

# ---------------------------------------------------------------- nhãn Điều / khoản / điểm
LABEL_RE = re.compile(r"^(?:Điều\s+(\d+)\.|(\d+[a-z]?)\.\s|([a-zđ]\d?)\)\s)")
LEVEL = {1: "dieu", 2: "khoan", 3: "diem"}
END_OF_DIEU = re.compile(r"^(Điều\s+\d+\.|Chương\s+[IVXLC]+|Mục\s+\d)")
QUOTES = "\"“”"


def label(text: str):
    """'b) Điều khiển...' -> ('diem', 'b'); '8a. Phạt...' -> ('khoan', '8a'); không có -> None."""
    m = LABEL_RE.match(text)
    if not m:
        return None
    level = next(i for i in (1, 2, 3) if m.group(i))
    return LEVEL[level], m.group(level)


def clean_quoted(text: str) -> str:
    """Bỏ dấu ngoặc kép bao nội dung mới: '"i) ... ;".' -> 'i) ... ;'."""
    text = text.strip().lstrip(QUOTES)
    return re.sub(r"[\"”]\.?$", "", text).strip()


# ---------------------------------------------------------------- tìm vị trí trong NĐ 168
def nonempty(doc):
    return [p for p in doc.paragraphs if p.text.strip()]


def span_dieu(paras, dieu):
    start = next(i for i, p in enumerate(paras) if re.match(rf"^Điều\s+{dieu}\.", p.text.strip()))
    end = next((i for i in range(start + 1, len(paras)) if END_OF_DIEU.match(paras[i].text.strip())),
               len(paras))
    return start, end


def span_child(paras, lo, hi, level, name):
    """Tìm khoản/điểm `name` trong [lo, hi); kết thúc ở nhãn cùng cấp hoặc cao hơn kế tiếp."""
    higher = {"khoan": ("dieu", "khoan"), "diem": ("dieu", "khoan", "diem")}[level]
    start = None
    for i in range(lo, hi):
        text = paras[i].text.strip()
        if text[:1] in QUOTES:        # đoạn trích văn bản khác: bỏ qua
            continue
        lb = label(text)
        if start is None:
            if lb == (level, name):
                start = i
        elif lb and lb[0] in higher:
            return start, i
    if start is None:
        raise LookupError(f"không thấy {level} {name}")
    return start, hi


def span_at(paras, dieu: int, khoan: str | None, diem: tuple = ()):
    """Vị trí [đầu, cuối) của Điều / khoản / (các) điểm trong danh sách đoạn."""
    lo, hi = span_dieu(paras, dieu)
    if khoan is None:
        return lo, hi
    lo, hi = span_child(paras, lo + 1, hi, "khoan", khoan)
    if not diem:
        return lo, hi
    first, _ = span_child(paras, lo + 1, hi, "diem", diem[0])
    _, last = span_child(paras, lo + 1, hi, "diem", diem[-1])
    return first, last


def find_span(paras, op: Op):
    return span_at(paras, op.dieu, op.khoan, op.diem)


# ---------------------------------------------------------------- tạo / xóa đoạn
def make_paragraph(template, text: str):
    """Tạo đoạn mới cùng định dạng với `template`, chỉ chứa `text` (không đánh số tự động)."""
    el = copy.deepcopy(template._p)
    first_run = el.find(qn("w:r"))
    for child in list(el):
        if child.tag != qn("w:pPr"):
            el.remove(child)
    if el.pPr is not None and el.pPr.find(qn("w:numPr")) is not None:
        el.pPr.remove(el.pPr.find(qn("w:numPr")))
    run = OxmlElement("w:r")
    if first_run is not None and first_run.find(qn("w:rPr")) is not None:
        run.append(copy.deepcopy(first_run.find(qn("w:rPr"))))
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    run.append(t)
    el.append(run)
    return el


def note_for(op: Op) -> str:
    verb = "Được bổ sung" if op.action.startswith("insert") else "Được sửa đổi, bổ sung"
    return f" ({verb} bởi {op.src} {NOTE_MARK})"


def new_texts(src_paras, op: Op) -> list[str]:
    """Lấy nội dung mới từ NĐ 238 và gắn ghi chú nguồn vào các đoạn cùng cấp với đoạn đầu."""
    a, b = op.content
    texts = [clean_quoted(src_paras[i]) for i in range(a, b + 1)]
    top = label(texts[0])
    return [t + note_for(op) if (top is None or (label(t) or (None,))[0] == top[0]) else t
            for t in texts]


# ---------------------------------------------------------------- áp dụng 1 thao tác
def apply(doc, src_paras, op: Op) -> str:
    paras = nonempty(doc)
    start, end = find_span(paras, op)
    texts = new_texts(src_paras, op)
    new_labels = [label(t) for t in texts]
    old_first = paras[start].text.strip()

    if op.action == "replace":
        old_labels = {label(p.text.strip()) for p in paras[start:end]} - {None}
        # Nhãn đầu tiên phải khớp: điểm i thay bằng điểm i, Điều 42 thay bằng Điều 42...
        if new_labels[0] != label(old_first):
            raise ValueError(f"nhãn không khớp: cũ {label(old_first)} / mới {new_labels[0]}")
        if op.diem and {l for l in new_labels if l} != old_labels:
            raise ValueError(f"tập điểm không khớp: cũ {old_labels} / mới {set(new_labels)}")
        anchor = paras[start]
        for t in texts:
            anchor._p.addprevious(make_paragraph(anchor, t))
        for p in paras[start:end]:
            p._p.getparent().remove(p._p)
        return f"thay {end - start} đoạn bằng {len(texts)} đoạn"

    if op.action in ("insert_after", "insert_before"):
        if new_labels[0] is None or new_labels[0][1] != op.new:
            raise ValueError(f"nội dung bổ sung phải bắt đầu bằng '{op.new}', thấy {new_labels[0]}")
        if op.action == "insert_before":
            ref = paras[start]
            for t in texts:
                ref._p.addprevious(make_paragraph(ref, t))
        else:
            ref = paras[end - 1]
            for t in reversed(texts):
                ref._p.addnext(make_paragraph(ref, t))
        return f"chèn {len(texts)} đoạn {'trước' if op.action == 'insert_before' else 'sau'} '{old_first[:30]}'"

    if op.action == "replace_para2":
        # 'Sửa đổi đoạn thứ hai điểm a': đoạn 2 của điểm là đoạn KHÔNG có nhãn ngay sau đoạn đầu
        if end - start < 2 or label(paras[start + 1].text.strip()) is not None:
            raise ValueError("điểm không có đoạn thứ hai")
        old = paras[start + 1]
        old._p.addprevious(make_paragraph(old, texts[0] + note_for(op)
                                          if NOTE_MARK not in texts[0] else texts[0]))
        old._p.getparent().remove(old._p)
        return "thay đoạn thứ hai"

    raise ValueError(f"thao tác lạ: {op.action}")


# ---------------------------------------------------------------- Điều 19: sửa cụm từ
# Ghi chú nguồn đã gắn ở bước trước, ví dụ " (Được sửa đổi, bổ sung bởi khoản 2 Điều 7 Nghị định...)".
# Phải TÁCH RA trước khi tìm cụm từ, nếu không "khoản 2" sẽ khớp nhầm vào chính ghi chú.
NOTE_RE = re.compile(r"\s\(Được [^()]*" + re.escape(NOTE_MARK) + r"\)")


def split_notes(text: str) -> tuple[str, str]:
    return NOTE_RE.sub("", text), "".join(NOTE_RE.findall(text))


def phrase_regex(phrase: str):
    """Khớp cụm từ với khoảng trắng linh hoạt (dấu cách, NBSP, 2 dấu cách) và không phân biệt hoa thường."""
    return re.compile(r"\s+".join(re.escape(w) for w in phrase.split()), re.IGNORECASE)


def set_text(p, text: str) -> None:
    """Ghi đè chữ của đoạn, giữ định dạng của run đầu tiên."""
    p._p.addprevious(make_paragraph(p, text))
    p._p.getparent().remove(p._p)


def tidy(text: str) -> str:
    """Dọn sau khi bỏ cụm từ: gộp dấu cách thừa, bỏ dấu cách trước dấu câu."""
    text = re.sub(r"[  ]{2,}", " ", text)
    return re.sub(r"\s+([,;.])", r"\1", text)


def transform(body: str, op: "PhraseOp") -> str:
    """Áp dụng 1 chỉ dẫn sửa cụm từ lên 1 đoạn, ĐÚNG CÂU CHỮ của NĐ 238.

    Nguyên tắc: không thêm / xóa / sửa chữ nào ngoài chỉ dẫn. Chỉ được phép:
    - thêm 1 dấu cách để ghép cụm từ bổ sung (không đổi nghĩa);
    - gộp dấu cách thừa sau khi bỏ cụm từ (không đổi nghĩa).
    Không tự ý bỏ dấu ';' ',' còn lại sau khi bỏ cụm từ, dù câu đọc hơi lạ.
    """
    rx = phrase_regex(op.phrase)
    if op.kind == "after":
        sep = "" if op.text[0] in ",;." else " "
        return rx.sub(lambda m: m.group(0) + sep + op.text, body)
    if op.kind == "before":
        return rx.sub(lambda m: op.text + " " + m.group(0), body)
    if op.kind == "replace":
        return rx.sub(op.text, body)
    if op.kind == "delete":
        return tidy(rx.sub("", body))
    raise ValueError(f"loại lạ: {op.kind}")


def loc_name(dieu, khoan, diem) -> str:
    return " ".join(([f"điểm {diem}"] if diem else []) + ([f"khoản {khoan}"] if khoan else [])
                    + [f"Điều {dieu}"])


def apply_phrase(doc, op: PhraseOp) -> list[str]:
    rx = phrase_regex(op.phrase)
    note = f" (Được sửa đổi, bổ sung bởi {op.src} {NOTE_MARK})"
    report = []
    # Bước 1: kiểm tra TẤT CẢ vị trí trước, chưa sửa gì (lỗi thì không sửa dở dang)
    plan = []
    for dieu, khoan, diem in op.where:
        paras = nonempty(doc)
        lo, hi = span_at(paras, dieu, khoan, (diem,) if diem else ())
        found = []
        for p in paras[lo:hi]:
            text = unicodedata.normalize("NFC", p.text.strip())
            if text[:1] in QUOTES:
                continue
            body, notes = split_notes(text)
            if n := len(rx.findall(body)):
                found.append((p, body, notes, n))
        total = sum(f[3] for f in found)
        where = loc_name(dieu, khoan, diem)
        if total == 0:
            raise LookupError(f"không thấy cụm từ tại {where}")
        if total > 1 and not op.allow_many:
            raise ValueError(f"cụm từ xuất hiện {total} lần tại {where}, không biết chọn chỗ nào")
        plan.append((where, found, total))

    # Bước 2: sửa
    for where, found, total in plan:
        for p, body, notes, _ in found:
            new = transform(body, op)
            set_text(p, new + notes + note)
            # Đoạn trích ngắn quanh chỗ sửa để soát bằng mắt
            pos = max(new.lower().find(op.text[:20].lower()), 0) if op.text else 0
            snippet = new[max(0, pos - 40):pos + 60].replace("\n", " ")
            report.append(f"{where:<24} {total} chỗ | …{snippet}…")
    return report


def apply_repeal(doc, src: str, dieu: int, khoan: str, diems: tuple) -> list[str]:
    report = []
    for d in diems:
        paras = nonempty(doc)
        start, end = span_at(paras, dieu, khoan, (d,))
        old = paras[start].text.strip()
        set_text(paras[start], f"{d}) (Được bãi bỏ bởi {src} {NOTE_MARK})")
        for p in paras[start + 1:end]:          # đoạn tiếp theo của cùng điểm (nếu có)
            p._p.getparent().remove(p._p)
        report.append(f"{loc_name(dieu, khoan, d):<24} bãi bỏ: {old[:70]}…")
    return report


def target_name(op: Op) -> str:
    parts = [f"điểm {','.join(op.diem)}"] if op.diem else []
    parts += [f"khoản {op.khoan}"] if op.khoan else []
    return " ".join(parts + [f"Điều {op.dieu}"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", help="ghi ra file khác thay vì sửa trực tiếp (để chạy thử)")
    args = parser.parse_args()

    doc = Document(TARGET)
    # Chống áp dụng 2 lần: nếu đã có ghi chú NĐ 238 thì dừng
    if any(NOTE_MARK in p.text for p in doc.paragraphs):
        sys.exit("File đã chứa sửa đổi của NĐ 238. Muốn làm lại: chạy merge_nd168 --force trước.")

    src_paras = [p.text.strip() for p in Document(SRC).paragraphs if p.text.strip()]

    errors = 0
    for n, op in enumerate(OPS, 1):
        try:
            result = apply(doc, src_paras, op)
            print(f"[{n:2}] OK   {op.src:<24} -> {op.action:<14} {target_name(op):<28} {result}")
        except (LookupError, ValueError, StopIteration) as e:
            errors += 1
            print(f"[{n:2}] LỖI  {op.src:<24} -> {op.action:<14} {target_name(op):<28} {e}")

    print("\n--- Điều 19: sửa cụm từ ---")
    changed = 0
    for op in PHRASE_OPS:
        try:
            lines = apply_phrase(doc, op)
            changed += len(lines)
            print(f"OK   {op.src} ({op.kind}) '{op.phrase[:45]}'")
            for line in lines:
                print(f"       {line}")
        except (LookupError, ValueError, StopIteration) as e:
            errors += 1
            print(f"LỖI  {op.src} ({op.kind}) '{op.phrase[:45]}': {e}")
    for rep in REPEALS:
        for line in apply_repeal(doc, *rep):
            changed += 1
            print(f"OK   {rep[0]} {line}")
    print(f"Số đoạn đã sửa ở Điều 19: {changed}")

    if errors:
        sys.exit(f"\n{errors} thao tác lỗi -> KHÔNG lưu file.")

    out = args.out or TARGET
    save_stable(doc, out)
    notes = sum(NOTE_MARK in p.text for p in Document(out).paragraphs)
    print(f"\nĐã lưu: {out}")
    print(f"Số đoạn có ghi chú NĐ 238: {notes}\n")
    if not verify(out):
        sys.exit("Kiểm tra cấu trúc KHÔNG đạt.")
    print("\nKiểm tra cấu trúc đạt.")


if __name__ == "__main__":
    main()
