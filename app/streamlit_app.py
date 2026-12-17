# Bước 4.1-4.2: giao diện chat. Chạy API trước (python -X utf8 -m src.api.main), rồi: streamlit run app/streamlit_app.py
# Giao diện CHỈ gọi API qua HTTP, không import code trong src/ -> tách được thành container riêng khi deploy.
# Màu sắc: .streamlit/config.toml
import os

import requests
import streamlit as st
from dotenv import load_dotenv

from formatting import citation_badges, format_answer, source_markdown, source_title 

load_dotenv()
API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
TIMEOUT_S = 120   # API đã tự thử lại Gemini tối đa ~2 phút (bước 3.4)


# Gửi câu hỏi tới POST /ask, trả về JSON (AskResponse của bước 3.1)
def ask_api(question: str) -> dict:
    r = requests.post(f"{API_URL}/ask", json={"question": question}, timeout=TIMEOUT_S)
    r.raise_for_status()
    return r.json()


# Vẽ 1 câu trả lời: từ chối -> khung thông báo; có trả lời -> định dạng + nhãn trích dẫn + khung nguyên văn (4.2)
def show_answer(msg: dict) -> None:
    if msg["refused"]:
        st.info(msg["answer"], icon="ℹ️")
        return
    st.markdown(format_answer(msg["answer"]))
    if msg["citations"]:
        st.markdown("**Căn cứ:** " + citation_badges(msg["citations"]))
    for src in msg.get("sources", []):   # nguyên văn lấy thẳng từ văn bản luật, không qua Gemini
        with st.expander(source_title(src)):
            st.markdown(source_markdown(src))
    if msg.get("not_found"):
        st.caption("⚠️ Không tra được nguyên văn cho: " + "; ".join(msg["not_found"]))


st.set_page_config(page_title="Tra cứu mức phạt giao thông", page_icon="🚦", layout="centered")

with st.sidebar:
    st.markdown("### 🚦 Về chatbot")
    st.markdown("**Nguồn:** Nghị định 168/2024/NĐ-CP, đã hợp nhất sửa đổi của Nghị định 238/2026/NĐ-CP "
                "(hiệu lực 15/8/2026).")
    st.markdown("**Cách trả lời:** chỉ dựa trên văn bản luật, trích dẫn điểm / khoản / Điều. "
                "Không có trong văn bản thì trả lời *không có thông tin*.")
    st.markdown("**Lưu ý:** nói rõ loại xe và thời điểm vi phạm (ví dụ *tháng 3/2026*) để có mức phạt đúng.")
    st.caption("Thông tin tham khảo, không thay thế tư vấn pháp lý.")
    if st.button("🗑️ Xóa hội thoại", use_container_width=True):
        st.session_state.messages = []

st.title("🚦 Tra cứu mức phạt giao thông")
st.caption("Hỏi bằng tiếng Việt về mức phạt vi phạm giao thông đường bộ")

if "messages" not in st.session_state:   # lịch sử chat, giữ qua các lần Streamlit chạy lại script
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        if m["role"] == "user":
            st.markdown(m["content"])
        else:
            show_answer(m)

if question := st.chat_input("Ví dụ: Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"):
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Đang tra cứu văn bản luật..."):
            data = ask_api(question)
        msg = {"role": "assistant", "answer": data["answer"], "refused": data["refused"], "citations": data["citations"],
               "sources": data.get("sources", []), "not_found": data.get("not_found", [])}
        show_answer(msg)
    st.session_state.messages.append(msg)
