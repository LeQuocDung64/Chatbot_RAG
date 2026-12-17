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


# ---------- bước 4.2: khung nguyên văn luật (lấy thẳng từ "sources" của API, không qua Gemini) ----------

LOAI_TEXT = {"sua_doi": "sửa đổi, bổ sung", "bo_sung": "bổ sung", "bai_bo": "bãi bỏ"}   # giống src/rag/pipeline.py
LIST_START_RE = re.compile(r"^(\d+)\.(?=\s)")   # "2. Phạt tiền..." -> markdown hiểu là danh sách đánh số, tự đánh lại số


# 1 dòng luật -> markdown hiện đúng nguyên văn: chặn ký tự đặc biệt và chặn biến "2." thành danh sách
def law_line(line: str) -> str:
    return LIST_START_RE.sub(r"\1\\.", escape_md(line))


# "2026-08-15" -> "15/8/2026"; rỗng -> "theo điều kiện" (hiệu lực riêng không có ngày cụ thể)
def vn_date(iso: str) -> str:
    if not iso:
        return "theo điều kiện"
    y, m, d = iso.split("-")
    return f"{int(d)}/{int(m)}/{y}"


# Tiêu đề khung: "Xem nguyên văn: điểm h khoản 2 Điều 7 · Nghị định 168/2024/NĐ-CP"
def source_title(src: dict) -> str:
    return f"Xem nguyên văn: {src['vi_tri']} · {src['van_ban']}"


# Nội dung khung: câu dẫn khoản + nội dung (nguyên văn), ghi chú sửa đổi, hiệu lực riêng, chuyển tiếp, bản trước sửa đổi
def source_markdown(src: dict) -> str:
    parts = [law_line(x) for x in src.get("cau_dan", []) + src.get("noi_dung", [])]
    notes = [f"Được {LOAI_TEXT.get(n['loai'], n['loai'])} bởi {n['can_cu']}" for n in src.get("sua_doi", [])]
    notes += [f"Hiệu lực riêng: từ {vn_date(r['tu_ngay'])} ({r['can_cu']})" for r in src.get("hieu_luc", [])]
    parts += [f"*({escape_md(n)})*" for n in notes]
    if t := src.get("chuyen_tiep"):   # vị trí bị NĐ 238 sửa + câu hỏi có thời điểm
        parts.append(f"**Quy định chuyển tiếp** ({t['vi_tri']} {escape_md(t['van_ban'])}, "
                     f"hiệu lực từ {vn_date(t['hieu_luc_tu'])}):")
        parts += [law_line(x) for x in t["nguyen_van"]]
    if o := src.get("truoc_sua_doi"):
        parts.append("**Nguyên văn trước sửa đổi** (Nghị định 168/2024/NĐ-CP bản gốc):")
        if o["moi"]:
            parts.append("*(Bản gốc không có vị trí này: được bổ sung mới bởi Nghị định số 238/2026/NĐ-CP)*")
        parts += [law_line(x) for x in o.get("cau_dan", []) + o.get("lines", [])]
    return "\n\n".join(parts)   # dòng trống giữa các đoạn: markdown không dồn thành 1 đoạn


# Bước 4.3: thời gian xử lý -> "⏱️ 2,3 giây · tìm kiếm 85 ms · Gemini 2150 ms" (câu bị chặn trước Gemini: llm_ms = 0)
def latency_text(lat: dict) -> str:
    total = f"{lat['total_ms'] / 1000:.1f}".replace(".", ",")
    gemini = f"Gemini {lat['llm_ms']} ms" if lat["llm_ms"] else "không gọi Gemini"
    return f"⏱️ {total} giây · tìm kiếm {lat['retrieve_ms']} ms · {gemini}"
