# Bước 6.3: reranker (cross-encoder) đọc câu hỏi + chunk CÙNG LÚC rồi chấm mức liên quan -> xếp lại ứng viên.
# Chính xác hơn embedding / BM25 (vốn chấm câu hỏi và chunk riêng rẽ) nhưng chậm -> chỉ chạy trên ~20 ứng viên.
import os
from functools import lru_cache

RERANK_MODEL = "BAAI/bge-reranker-v2-m3"
RERANK_MODES = ("on", "off")
DEFAULT_RERANK = "off"
CANDIDATES = 20       # số ứng viên lấy từ bước tìm (hybrid / semantic) để reranker xếp lại
MAX_LENGTH = 512      # token cho (câu hỏi + chunk); chunk dài nhất ~1600 ký tự ~ 450 token
BATCH_SIZE = 4        # số cặp chấm cùng lúc; CPU thì nhỏ cho đỡ tốn RAM


# Bật / tắt reranker: biến môi trường RERANK (mặc định DEFAULT_RERANK); sai giá trị thì báo lỗi rõ
def rerank_on() -> bool:
    mode = os.getenv("RERANK") or DEFAULT_RERANK
    if mode not in RERANK_MODES:
        raise RuntimeError(f"RERANK='{mode}' không hợp lệ, chọn một trong: {', '.join(RERANK_MODES)}")
    return mode == "on"


# Nạp reranker 1 lần (~2,3 GB vào RAM)
@lru_cache(maxsize=1)
def get_reranker():
    from sentence_transformers import CrossEncoder   # import chậm, nên để trong hàm
    return CrossEncoder(RERANK_MODEL, max_length=MAX_LENGTH, device="cpu")


# Chấm từng cặp (câu hỏi, chunk), gán vào hit.rerank, trả về k hit điểm cao nhất (score cosine giữ nguyên)
def rerank(question: str, hits: list, k: int, model=None) -> list:
    if not hits:
        return []
    model = model or get_reranker()
    scores = model.predict([(question, h.text) for h in hits], batch_size=BATCH_SIZE, show_progress_bar=False)
    for h, s in zip(hits, scores):
        h.rerank = float(s)
    return sorted(hits, key=lambda h: -h.rerank)[:k]
