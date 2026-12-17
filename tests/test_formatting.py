# Bước 4.1: định dạng câu trả lời trên giao diện (chỉ thêm markdown, không đổi chữ)
import re

import pytest

from app.formatting import citation_badges, escape_md, format_answer, split_points

ONE = "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP)."
TWO = ONE + " Người được chở không đội mũ: phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm b khoản 5 Điều 12)."


# Bỏ ký hiệu markdown đã thêm -> phải ra đúng chữ ban đầu
def plain(md: str) -> str:
    md = re.sub(r"^- ", "", md, flags=re.M).replace("**", "")
    return re.sub(r"\\([$*_\[\]])", r"\1", md).replace("\n", " ")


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
