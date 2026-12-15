"""Cấu hình chung của project.

Mọi tham số (key, tên model, đường dẫn...) đều đọc ở ĐÂY,
các file khác chỉ việc `from src.config import ...`.
Lợi ích: muốn đổi model hay đường dẫn chỉ sửa 1 chỗ.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Thư mục gốc project = thư mục cha của src/
ROOT_DIR = Path(__file__).resolve().parent.parent

# Nạp các biến trong file .env vào os.environ.
# Trên Docker/HF Spaces không có file .env, biến được truyền từ ngoài vào,
# load_dotenv sẽ bỏ qua êm, không báo lỗi.
load_dotenv(ROOT_DIR / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Embedding model (bước 1.5): chạy trên máy, tải từ Hugging Face lần đầu (~2,3 GB)
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3")

# Đường dẫn dữ liệu (dùng từ giai đoạn 1)
RAW_DIR = ROOT_DIR / "data" / "raw"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
VECTORSTORE_DIR = ROOT_DIR / "vectorstore"
LOG_DIR = ROOT_DIR / "logs"
