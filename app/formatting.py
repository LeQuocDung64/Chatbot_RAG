# Bước 4.1: định dạng câu trả lời cho dễ đọc. CHỈ thêm ký hiệu markdown (**, gạch đầu dòng), KHÔNG đổi chữ nào.
import re

MONEY_RE = re.compile(r"\d{1,3}(?:\.\d{3})+ đồng")            # 400.000 đồng, 1.000.000 đồng
SENTENCE_END_RE = re.compile(r"(?<=[.;])\s+(?=\S)")            # chỗ có thể tách câu: sau '.' hoặc ';' + dấu cách


# Tách câu trả lời thành các ý: chỉ tách khi câu sau bắt đầu bằng chữ in hoa (tránh tách giữa "NĐ-CP). và ...")
def split_points(text: str) -> list[str]:
    points: list[str] = []
    for part in SENTENCE_END_RE.split(text.strip()):
        if points and not part[:1].isupper():
            points[-1] += " " + part
        else:
            points.append(part)
    return points


# Chặn ký tự markdown đặc biệt trong chữ luật: '$' (Streamlit hiểu là công thức), '*', '_' , '[' ']'
def escape_md(text: str) -> str:
    return re.sub(r"([$*_\[\]])", r"\\\1", text)


# Câu trả lời -> markdown: tô đậm số tiền; nhiều ý thì mỗi ý 1 gạch đầu dòng
def format_answer(text: str) -> str:
    points = [MONEY_RE.sub(lambda m: f"**{m.group(0)}**", escape_md(p)) for p in split_points(text)]
    return points[0] if len(points) == 1 else "\n".join(f"- {p}" for p in points)


# Trích dẫn -> nhãn xanh của Streamlit, ví dụ :blue-badge[điểm h khoản 2 Điều 7]
def citation_badges(citations: list[str]) -> str:
    return " ".join(f":blue-badge[{escape_md(c)}]" for c in citations)
