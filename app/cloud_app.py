# Bước 9.5: điểm vào cho Streamlit Community Cloud (không Docker, không server API riêng).
# Khi deploy chọn Main file path = app/cloud_app.py; key Gemini dán vào Secrets: GEMINI_API_KEY = "..."
import os
import runpy
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "app")):   # import được src/ và formatting.py
    if p not in sys.path:
        sys.path.insert(0, p)


# Key trong Secrets -> biến môi trường; phải chạy TRƯỚC khi import src.config
def load_secret_key() -> None:
    if os.getenv("GEMINI_API_KEY"):
        return
    try:
        key = st.secrets.get("GEMINI_API_KEY")
    except Exception:   # không có secrets.toml (chạy trên máy)
        key = None
    if key:
        os.environ["GEMINI_API_KEY"] = str(key)


# Lý do phải dựng index (rỗng = dùng được ngay)
def index_problems() -> list[str]:
    from src.indexing.build_index import (LAW_TEXT_FILE, LAW_TEXT_OLD_FILE, TRANSITION_FILE, get_collection,
                                          stale_reasons)
    missing = [f.name for f in (LAW_TEXT_FILE, LAW_TEXT_OLD_FILE, TRANSITION_FILE) if not f.exists()]
    if missing:
        return [f"thiếu {', '.join(missing)}"]
    try:
        col = get_collection()
    except RuntimeError as e:
        return [str(e)]
    return (["index rỗng"] if col.count() == 0 else []) + stale_reasons(col.metadata or {})


# Chưa có index (máy Streamlit Cloud mới) -> dựng từ file luật Word bằng build_index; mỗi tiến trình chạy 1 lần
@st.cache_resource(show_spinner="Lần đầu khởi động: đang dựng index từ file luật (khoảng 5 phút)...")
def ensure_index() -> str:
    if not index_problems():
        return "có sẵn"
    from src.indexing import build_index
    argv, sys.argv = sys.argv, [sys.argv[0]]   # build_index đọc cờ dòng lệnh: không để cờ của Streamlit lọt vào
    try:
        build_index.main()
    except SystemExit as e:   # build_index tự kiểm tra và thoát 1 nếu index lỗi
        raise RuntimeError("Dựng index không đạt kiểm tra, xem log của app") from e
    finally:
        sys.argv = argv
    return "vừa dựng"


# Streamlit chạy file này với __name__ == "__main__"; test import thì không chạy phần dưới
if __name__ == "__main__":
    load_secret_key()
    ensure_index()
    os.environ["API_URL"] = "direct"
    runpy.run_path(str(ROOT / "app" / "streamlit_app.py"), run_name="__main__")
