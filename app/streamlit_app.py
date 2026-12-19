# Bước 4.1-4.3: giao diện chat. Chạy API trước (python -X utf8 -m src.api.main), rồi: streamlit run app/streamlit_app.py
# Giao diện gọi API qua HTTP -> tách được thành container riêng khi deploy.
# Bước 9.5: API_URL=direct (Streamlit Cloud) -> chạy chính APIngay trong tiến trình, không cần server riêng.
# Màu sắc: .streamlit/config.toml
import os

import requests
import streamlit as st
from dotenv import load_dotenv

from formatting import citation_badges, format_answer, latency_text, source_markdown, source_title 

load_dotenv()
API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
TIMEOUT_S = 120   # API đã tự thử lại Gemini tối đa ~2 phút (bước 3.4)
MAX_CHARS = 500   # khớp max_length của AskRequest (bước 3.1)

# Bước 4.3: kind trong ErrorDetail của API (bước 3.4) -> lời nhắn cho người dùng
ERROR_HINT = {
    "quota": "Đã hết lượt gọi Gemini miễn phí tạm thời. Đợi khoảng 1 phút rồi hỏi lại.",
    "overloaded": "Gemini đang quá tải. Thử hỏi lại sau ít phút.",
    "timeout": "Gemini trả lời quá lâu. Thử hỏi lại.",
    "bad_output": "Gemini trả về kết quả không đọc được. Thử hỏi lại hoặc diễn đạt khác.",
    "config": "Máy chủ API chưa cấu hình đúng (khóa Gemini hoặc tên model). Kiểm tra file .env của API (trên Streamlit Cloud: mục Secrets).",
}


# Lỗi khi gọi API: text = lời nhắn thân thiện, detail = chi tiết kỹ thuật từ máy chủ (nếu có)
class ApiError(Exception):
    def __init__(self, text: str, detail: str = ""):
        super().__init__(text)
        self.text, self.detail = text, detail


# Bước 9.5: nạp API (model + index) MỘT lần cho cả app, gọi /ask trong bộ nhớ
@st.cache_resource(show_spinner="Đang nạp model tìm kiếm (khoảng 1 phút, chỉ lần đầu mở app)...")
def local_api():
    from fastapi.testclient import TestClient
    from src.api.main import app
    client = TestClient(app, raise_server_exceptions=False)   # lỗi server -> HTTP 500 như API thật
    client.__enter__()                                        # chạy lifespan: nạp model + index
    return client


# Gửi câu hỏi tới POST /ask: qua HTTP, hoặc gọi thẳng khi API_URL=direct
def post_ask(question: str):
    if API_URL == "direct":
        return local_api().post("/ask", json={"question": question})
    return requests.post(f"{API_URL}/ask", json={"question": question}, timeout=TIMEOUT_S)


# Gửi câu hỏi tới POST /ask, trả về JSON (AskResponse của bước 3.1); mọi lỗi -> ApiError
def ask_api(question: str) -> dict:
    try:
        r = post_ask(question)
    except requests.ConnectionError as e:   # đặt trước Timeout: ConnectTimeout thuộc cả hai, nghĩa là không tới được máy chủ
        raise ApiError(f"Không kết nối được máy chủ API ({API_URL}). "
                       "Hãy chạy API trước: `python -X utf8 -m src.api.main`") from e
    except requests.Timeout as e:
        raise ApiError(f"API không trả lời sau {TIMEOUT_S} giây. Thử hỏi lại sau.") from e
    if r.status_code == 422:
        raise ApiError(f"Câu hỏi không hợp lệ: cần từ 3 đến {MAX_CHARS} ký tự.")
    if r.status_code >= 400:
        try:
            body = r.json()
        except ValueError:   # lỗi không phải JSON (ví dụ proxy trả HTML)
            body = {}
        body = body if isinstance(body, dict) else {}
        text = ERROR_HINT.get(body.get("kind"), f"Máy chủ API gặp lỗi (HTTP {r.status_code}). Thử hỏi lại sau.")
        raise ApiError(text, body.get("message", ""))
    return r.json()


# Vẽ 1 câu trả lời: lỗi -> khung đỏ (4.3); từ chối -> khung thông báo;
# có trả lời -> định dạng + nhãn trích dẫn + khung nguyên văn (4.2); cuối cùng là thời gian xử lý (4.3)
def show_answer(msg: dict) -> None:
    if msg.get("error"):
        st.error(msg["error"], icon="⚠️")
        if msg.get("detail"):
            st.caption("Chi tiết: " + msg["detail"])
        return
    if msg["refused"]:
        st.info(msg["answer"], icon="ℹ️")
    else:
        st.markdown(format_answer(msg["answer"]))
        if msg["citations"]:
            st.markdown("**Căn cứ:** " + citation_badges(msg["citations"]))
        for src in msg.get("sources", []):   # nguyên văn lấy thẳng từ văn bản luật, không qua Gemini
            with st.expander(source_title(src)):
                st.markdown(source_markdown(src))
        if msg.get("not_found"):
            st.caption("⚠️ Không tra được nguyên văn cho: " + "; ".join(msg["not_found"]))
    if msg.get("latency_ms"):
        st.caption(latency_text(msg["latency_ms"]))


st.set_page_config(page_title="Tra cứu mức phạt giao thông", page_icon="🚦", layout="centered")

with st.sidebar:
    st.markdown("### 🚦 Về chatbot")
    st.markdown("**Nguồn:** Nghị định 168/2024/NĐ-CP, đã hợp nhất sửa đổi của Nghị định 238/2026/NĐ-CP "
                "(hiệu lực 15/8/2026).")
    st.markdown("**Cách trả lời:** chỉ dựa trên văn bản luật, trích dẫn điểm / khoản / Điều. "
                "Không có trong văn bản thì trả lời *không có thông tin*.")
    st.markdown("**Lưu ý:** nói rõ loại xe và thời điểm vi phạm (ví dụ *tháng 3/2026*) để có mức phạt đúng.")
    st.caption("Thông tin tham khảo, không thay thế tư vấn pháp lý.")
    if st.button("Xóa hội thoại", use_container_width=True):
        st.session_state.messages = []

st.title("🚦 Tra cứu mức phạt giao thông")
st.caption("Hỏi bằng tiếng Việt về mức phạt vi phạm giao thông đường bộ")

if API_URL == "direct":   # 9.5: nạp model ngay khi mở trang, không để câu hỏi đầu tiên phải chờ
    local_api()

if "messages" not in st.session_state:   # lịch sử chat, giữ qua các lần Streamlit chạy lại script
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        if m["role"] == "user":
            st.markdown(m["content"])
        else:
            show_answer(m)

if question := st.chat_input("Ví dụ: Xe máy không đội mũ bảo hiểm phạt bao nhiêu?", max_chars=MAX_CHARS):
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Đang tra cứu văn bản luật..."):
                data = ask_api(question)
            msg = {"role": "assistant", "answer": data["answer"], "refused": data["refused"],
                   "citations": data["citations"], "sources": data.get("sources", []),
                   "not_found": data.get("not_found", []), "latency_ms": data.get("latency_ms")}
        except ApiError as e:   # lỗi cũng lưu vào lịch sử để vẽ lại đúng như lúc hỏi
            msg = {"role": "assistant", "error": e.text, "detail": e.detail}
        show_answer(msg)
    st.session_state.messages.append(msg)
