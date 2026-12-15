"""Gắn nhãn cấu trúc (Chương, Mục, Điều, khoản, điểm) cho từng khối đã làm sạch.

Dùng chung cho:
- bước 1.4: chunk theo ký tự vẫn biết mình nằm ở Điều/khoản nào (để trích dẫn ở giai đoạn 2);
- giai đoạn 6: chunk theo Điều/khoản dùng lại luôn các nhãn này.

Cơ chế: đọc lần lượt từ trên xuống, giữ "vị trí hiện tại" (đang ở Điều mấy, khoản mấy...).
Gặp dòng mở đầu bằng nhãn thì cập nhật vị trí; các dòng khác thừa hưởng vị trí hiện tại.
  "Chương II"      -> chuong = "II" (dòng kế tiếp là tên chương)
  "Mục 1"          -> muc = "1"
  "Điều 6. Xử..."  -> dieu = 6, tieu_de_dieu = "Xử...", xóa khoản/điểm
  "2. Phạt..."     -> khoan = "2", xóa điểm        (có cả khoản bổ sung: "1a.", "8a.")
  "đ) Điều..."     -> diem = "đ"

Bẫy: Điều 52 TRÍCH DẪN nội dung sửa đổi Nghị định 100 trong ngoặc kép “...”, bên trong có
nhãn "2a.", "d)"... của văn bản KHÁC. Đoạn trích có thể dài nhiều dòng, dòng giữa không bắt đầu
bằng “. Nên phải đếm ngoặc kép để biết đang ở trong trích dẫn hay không; trong trích dẫn thì
KHÔNG cập nhật vị trí.
"""
import re
from dataclasses import dataclass, field

from src.ingest.cleaner import CleanBlock

DIEU_RE = re.compile(r"^Điều (\d+)\.\s*(.*)$")
KHOAN_RE = re.compile(r"^(\d+[a-z]?)\.\s")
DIEM_RE = re.compile(r"^([a-zđ]\d?)\)(\s|$)")      # "$": điểm bị bãi bỏ chỉ còn "d)"
CHUONG_RE = re.compile(r"^Chương ([IVXLC]+)$")
MUC_RE = re.compile(r"^Mục (\d+)$")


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

    @property
    def vi_tri(self) -> str:
        """Vị trí theo cách viết của luật: 'điểm a khoản 2 Điều 6'."""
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
