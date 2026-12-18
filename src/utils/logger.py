# Bước 7.1: ghi mỗi request /ask thành 1 dòng JSON trong logs/requests.jsonl (thư mục logs/ đã gitignore).
import json
import os
import threading
from datetime import datetime
from pathlib import Path

from src.config import LOG_DIR

LOG_FILE = LOG_DIR / "requests.jsonl"
_lock = threading.Lock()   # FastAPI chạy mỗi request trong 1 thread: khóa để 2 dòng không ghi chen nhau


# File log đang dùng: biến môi trường REQUEST_LOG nếu có, không thì logs/requests.jsonl
def log_file() -> Path:
    return Path(os.getenv("REQUEST_LOG") or LOG_FILE)


# Gom thông tin 1 request thành dict; request lỗi Gemini thì không có thời gian từng bước
def make_record(question: str, total_ms: int, status: int = 200, retrieve_ms: int | None = None,
                llm_ms: int | None = None, refused: bool | None = None, llm_skipped: bool | None = None,
                error: str | None = None) -> dict:
    return {"time": datetime.now().astimezone().isoformat(timespec="seconds"), "question": question,
            "status": status, "retrieve_ms": retrieve_ms, "llm_ms": llm_ms, "total_ms": total_ms,
            "refused": refused, "llm_skipped": llm_skipped, "error": error}


# Nối 1 dòng vào cuối file; ghi lỗi (đầy ổ, không có quyền) chỉ in cảnh báo, không làm hỏng câu trả lời
def write_record(record: dict, path: Path | None = None) -> bool:
    path = Path(path or log_file())
    line = json.dumps(record, ensure_ascii=False) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _lock, path.open("a", encoding="utf-8") as f:
            f.write(line)
        return True
    except OSError as e:
        print(f"Không ghi được log {path}: {e}", flush=True)
        return False


# Đọc lại toàn bộ log thành list dict (dùng cho test và bước 7.2); bỏ qua dòng hỏng
def read_records(path: Path | None = None) -> list[dict]:
    path = Path(path or log_file())
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records
