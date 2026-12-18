# Bước 6.5: mở rộng truy vấn (query expansion). Người dùng nói kiểu đời thường ("xe máy", "vượt đèn đỏ"),  
# luật viết ("xe mô tô, xe gắn máy", "không chấp hành hiệu lệnh của đèn tín hiệu giao thông") -> tìm trượt.

import os
import re
import unicodedata

EXPAND_MODES = ("on", "off")
DEFAULT_EXPAND = "on"

# (mẫu đời thường, cụm từ có nguyên văn trong luật). Chỉ từ thông dụng, không thêm từ chỉ để khớp bộ test
SYNONYMS = [
    (r"\bxe máy\b(?! chuyên dùng)", "xe mô tô, xe gắn máy"),   # "xe máy chuyên dùng" là Điều 8, giữ nguyên
    (r"\bvượt đèn (?:đỏ|vàng)\b", "chấp hành hiệu lệnh của đèn tín hiệu giao thông"),
    (r"\bbằng lái\b", "giấy phép lái xe"),
    (r"\b(?:cà vẹt|cà vẹc|cavet)\b", "chứng nhận đăng ký xe"),
    (r"\bgiấy tờ xe\b", "chứng nhận đăng ký xe"),
    (r"\b(?:csgt|cảnh sát giao thông)\b", "người thi hành công vụ"),
    (r"\b(?:thổi|đo) (?:nồng độ )?cồn\b", "kiểm tra về nồng độ cồn"),
    (r"\b(?:say xỉn|say rượu|say|nhậu|uống rượu|uống bia)\b", "nồng độ cồn"),
    (r"\bbật đèn\b", "sử dụng đèn chiếu sáng"),
]
_COMPILED = [(re.compile(p, re.IGNORECASE), legal) for p, legal in SYNONYMS]


# Bật / tắt: biến môi trường EXPAND (mặc định DEFAULT_EXPAND); sai giá trị thì báo lỗi rõ
def expand_on() -> bool:
    mode = os.getenv("EXPAND") or DEFAULT_EXPAND
    if mode not in EXPAND_MODES:
        raise RuntimeError(f"EXPAND='{mode}' không hợp lệ, chọn một trong: {', '.join(EXPAND_MODES)}")
    return mode == "on"


# Cụm từ luật cần ghép thêm (theo thứ tự từ điển, không trùng, bỏ cụm câu hỏi đã có sẵn)
def legal_terms(question: str) -> list[str]:
    q = unicodedata.normalize("NFC", question)
    out = []
    for pattern, legal in _COMPILED:
        if pattern.search(q) and legal not in out and legal.lower() not in q.lower():
            out.append(legal)
    return out


# Câu dùng để tìm kiếm: câu gốc + "(cụm từ luật; ...)"; không khớp mục nào thì giữ nguyên câu gốc
def expand(question: str) -> str:
    terms = legal_terms(question)
    return f"{question} ({'; '.join(terms)})" if terms else question
