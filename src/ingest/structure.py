# Gắn nhãn cấu trúc (Chương, Mục, Điều, khoản, điểm) cho từng khối đã làm sạch.
import re
from dataclasses import dataclass, field

from src.ingest.cleaner import CleanBlock

DIEU_RE = re.compile(r"^Điều (\d+)\.\s*(.*)$")
KHOAN_RE = re.compile(r"^(\d+[a-z]?)\.\s")
DIEM_RE = re.compile(r"^([a-zđ]\d?)\)(\s|$)")      # "$": điểm bị bãi bỏ chỉ còn "d)"
CHUONG_RE = re.compile(r"^Chương ([IVXLC]+)$")
MUC_RE = re.compile(r"^Mục (\d+)$")


# Khối đã gắn nhãn cấu trúc: Chương, Mục, Điều, khoản, điểm, có nằm trong trích dẫn không
@dataclass
class TaggedBlock:
    index: int
    text: str
    source: str
    sua_doi: list = field(default_factory=list)
    chuong: str | None = None
    ten_chuong: str | None = None
    muc: str | None = None
    ten_muc: str | None = None
    dieu: int | None = None
    tieu_de_dieu: str | None = None
    khoan: str | None = None
    diem: str | None = None
    trich_dan: bool = False      # True: nằm trong ngoặc kép (nội dung của văn bản khác)

    # Vị trí của khối theo cách viết của luật, ví dụ 'điểm a khoản 2 Điều 6'
    @property
    def vi_tri(self) -> str:
        if self.dieu is None:
            if self.chuong is None:
                return "Phần mở đầu"          # tên Nghị định, các căn cứ ban hành
            # dòng tiêu đề chương / mục (nằm trước Điều đầu tiên của chương / mục đó)
            return f"Mục {self.muc} Chương {self.chuong}" if self.muc else f"Chương {self.chuong}"
        parts = []
        if self.diem:
            parts.append(f"điểm {self.diem}")
        if self.khoan:
            parts.append(f"khoản {self.khoan}")
        parts.append(f"Điều {self.dieu}")
        return " ".join(parts)


# Đọc lần lượt các khối, gắn nhãn Chương/Mục/Điều/khoản/điểm (bỏ qua đoạn trích trong ngoặc kép)
def tag_blocks(blocks: list[CleanBlock]) -> list[TaggedBlock]:
    out: list[TaggedBlock] = []
    cur = dict(chuong=None, ten_chuong=None, muc=None, ten_muc=None,
               dieu=None, tieu_de_dieu=None, khoan=None, diem=None)
    quote_depth = 0            # > 0: đang ở trong ngoặc kép “ ... ”
    expect = None              # "ten_chuong" / "ten_muc": dòng kế tiếp là tên chương / mục

    for b in blocks:
        t = b.text
        quoted = quote_depth > 0 or t.startswith("“")
        quote_depth = max(0, quote_depth + t.count("“") - t.count("”"))

        if not quoted:
            if expect:                             # tên chương / tên mục
                cur[expect] = t
                expect = None
            elif m := CHUONG_RE.match(t):
                cur.update(chuong=m[1], ten_chuong=None, muc=None, ten_muc=None,
                           dieu=None, tieu_de_dieu=None, khoan=None, diem=None)
                expect = "ten_chuong"
            elif m := MUC_RE.match(t):
                cur.update(muc=m[1], ten_muc=None, dieu=None, tieu_de_dieu=None, khoan=None, diem=None)
                expect = "ten_muc"
            elif m := DIEU_RE.match(t):
                cur.update(dieu=int(m[1]), tieu_de_dieu=m[2], khoan=None, diem=None)
            elif cur["dieu"] is not None and (m := KHOAN_RE.match(t)):
                cur.update(khoan=m[1], diem=None)
            elif cur["dieu"] is not None and (m := DIEM_RE.match(t)):
                cur.update(diem=m[1])

        out.append(TaggedBlock(b.index, t, b.source, b.sua_doi, trich_dan=quoted, **cur))
    return out
