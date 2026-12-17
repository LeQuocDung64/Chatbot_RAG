# Bước 4.1-4.3: định dạng câu trả lời trên giao diện (chỉ thêm markdown, không đổi chữ)
import re

import pytest

from app.formatting import (citation_badges, escape_md, format_answer, latency_text, law_line, source_markdown,
                            source_title, split_points, vn_date)

ONE = "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP)."
TWO = ONE + " Người được chở không đội mũ: phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm b khoản 5 Điều 12)."


# Bỏ ký hiệu markdown đã thêm -> phải ra đúng chữ ban đầu
def plain(md: str) -> str:
    md = re.sub(r"^- ", "", md, flags=re.M).replace("**", "")
    return re.sub(r"\\([$*_\[\].])", r"\1", md).replace("\n", " ")


def test_one_sentence_bold_money():
    assert format_answer(ONE) == ("Phạt tiền từ **400.000 đồng** đến **600.000 đồng** "
                                  "(điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP).")


def test_many_sentences_become_bullets():
    md = format_answer(TWO)
    assert md.count("\n- ") == 1 and md.startswith("- Phạt tiền")


@pytest.mark.parametrize("text", [ONE, TWO, "Phạt 1.000.000 đồng; trừ 2 điểm giấy phép lái xe.",
                                  "Mức phạt $5 *x* _y_ [z]", "Chở trẻ em dưới 10 tuổi và chiều cao dưới 1,35 mét."],
                         ids=["one-sentence", "two-sentences", "semicolon", "markdown-chars", "decimal-comma"])
def test_text_unchanged(text):
    assert plain(format_answer(text)) == text   # chữ luật giữ nguyên, chỉ thêm định dạng


def test_no_split_before_lowercase():
    # "... Điều 7. và ..." không tách vì câu sau viết thường
    assert split_points("Theo Điều 7. và khoản 2 Điều 12.") == ["Theo Điều 7. và khoản 2 Điều 12."]
    assert split_points("A. Bb; Cc.") == ["A.", "Bb;", "Cc."]


def test_escape_and_badges():
    assert escape_md("$5") == r"\$5"
    assert citation_badges(["điểm h khoản 2 Điều 7", "Điều 21"]) == ":blue-badge[điểm h khoản 2 Điều 7] :blue-badge[Điều 21]"


# ---------- bước 4.2: khung nguyên văn ----------

SRC = {"vi_tri": "điểm m khoản 3 Điều 6", "van_ban": "Nghị định 168/2024/NĐ-CP",
       "cau_dan": ["3. Phạt tiền từ 800.000 đồng đến 1.000.000 đồng đối với người điều khiển xe thực hiện một trong các hành vi vi phạm sau đây:"],
       "noi_dung": ["m) Chở trẻ em dưới 10 tuổi và chiều cao dưới 1,35 mét trên xe ô tô ngồi cùng hàng ghế với người lái xe;"],
       "sua_doi": [{"loai": "sua_doi", "can_cu": "khoản 2 Điều 2 Nghị định số 238/2026/NĐ-CP"}],
       "hieu_luc": [], "chuyen_tiep": None, "truoc_sua_doi": None}


@pytest.mark.parametrize("line", ["3. Phạt tiền từ 800.000 đồng:", "12. Phạt tiền", "8a. Phạt tiền", "m) Chở trẻ em;",
                                  "Điều 7. Xử phạt", "1,35 mét"], ids=["khoan-3", "khoan-12", "khoan-8a", "diem", "dieu", "decimal"])
def test_law_line_shows_verbatim(line):
    md = law_line(line)
    assert not re.match(r"^\d+\.\s", md)      # không còn dạng "3. " ở đầu -> markdown không biến thành danh sách
    assert plain(md) == line                   # bỏ ký hiệu chặn đi -> đúng nguyên văn


def test_source_markdown_basic():
    md = source_markdown(SRC)
    assert source_title(SRC) == "Xem nguyên văn: điểm m khoản 3 Điều 6 · Nghị định 168/2024/NĐ-CP"
    paras = md.split("\n\n")
    assert [plain(x) for x in paras[:2]] == SRC["cau_dan"] + SRC["noi_dung"]   # câu dẫn trước, điểm sau, đúng nguyên văn
    assert paras[2] == "*(Được sửa đổi, bổ sung bởi khoản 2 Điều 2 Nghị định số 238/2026/NĐ-CP)*"
    assert "chuyển tiếp" not in md and "trước sửa đổi" not in md   # null -> không hiện


def test_source_markdown_dated_question():
    src = SRC | {"chuyen_tiep": {"van_ban": "Nghị định số 238/2026/NĐ-CP", "vi_tri": "Điều 21", "nguyen_van": ["Trường hợp ..."],
                                 "hieu_luc_tu": "2026-08-15", "hieu_luc_nguyen_van": "1. ..."},
                 "truoc_sua_doi": {"lines": ["m) bản cũ;"], "cau_dan": ["3. Phạt tiền cũ:"], "moi": False},
                 "hieu_luc": [{"vi_tri": "x", "can_cu": "khoản 2 Điều 53", "tu_ngay": "", "nguyen_van": "..."}]}
    md = source_markdown(src)
    assert "*(Hiệu lực riêng: từ theo điều kiện (khoản 2 Điều 53))*" in md
    assert "**Quy định chuyển tiếp** (Điều 21 Nghị định số 238/2026/NĐ-CP, hiệu lực từ 15/8/2026):" in md
    assert md.endswith("**Nguyên văn trước sửa đổi** (Nghị định 168/2024/NĐ-CP bản gốc):\n\n3\\. Phạt tiền cũ:\n\nm) bản cũ;")
    new = source_markdown(src | {"truoc_sua_doi": {"lines": [], "cau_dan": [], "moi": True}})
    assert "được bổ sung mới bởi Nghị định số 238/2026/NĐ-CP" in new


def test_vn_date():
    assert vn_date("2026-08-15") == "15/8/2026" and vn_date("2027-01-01") == "1/1/2027" and vn_date("") == "theo điều kiện"


# Bước 4.3: dòng thời gian xử lý (dấu phẩy thập phân kiểu Việt Nam; câu bị chặn trước Gemini)
@pytest.mark.parametrize("lat, expected", [
    ({"retrieve_ms": 85, "llm_ms": 2150, "total_ms": 2300}, "⏱️ 2,3 giây · tìm kiếm 85 ms · Gemini 2150 ms"),
    ({"retrieve_ms": 80, "llm_ms": 0, "total_ms": 82}, "⏱️ 0,1 giây · tìm kiếm 80 ms · không gọi Gemini"),
], ids=["gemini", "no-gemini"])
def test_latency_text(lat, expected):
    assert latency_text(lat) == expected
