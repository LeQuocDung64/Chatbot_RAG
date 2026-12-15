"""Bước 1.5: biến văn bản thành vector bằng bge-m3 (chạy trên CPU của máy).

Chạy thử từ thư mục gốc project (lần đầu tải model ~2,3 GB về thư mục cache của Hugging Face):
    python -m src.indexing.embedder

Embedding là gì: mô hình đọc 1 đoạn văn, trả về 1 vector 1024 số. Hai đoạn cùng nghĩa
-> 2 vector gần nhau. Đo "gần" bằng cosine similarity (1 = giống hệt, ~0 = không liên quan).
Vì vector đã được chuẩn hóa (độ dài = 1) nên cosine = tích vô hướng, tính rất nhanh.

Vì sao bge-m3: hiểu tiếng Việt tốt, đọc được văn bản dài (8192 token) nên chunk 1000 ký tự
không bị cắt cụt, chạy miễn phí không giới hạn, và có đầu ra sparse dùng cho hybrid ở giai đoạn 6.
bge-m3 KHÔNG cần thêm tiền tố "query:" / "passage:" như họ e5.
"""
import time
from functools import lru_cache

import numpy as np

from src.config import EMBEDDING_MODEL

# Chunk dài nhất ~1000 ký tự tiếng Việt, khoảng 300-450 token -> 512 là đủ, nhanh hơn để 8192.
# Nếu sau này chunk dài hơn (giai đoạn 6: chunk theo Điều), tăng số này lên.
MAX_SEQ_LENGTH = 512
BATCH_SIZE = 8         # số đoạn embed cùng lúc; CPU thì nhỏ cho đỡ tốn RAM


@lru_cache(maxsize=1)
def get_model():
    """Nạp model 1 lần duy nhất (mất vài giây đến vài chục giây), các lần sau dùng lại."""
    from sentence_transformers import SentenceTransformer   # import chậm, nên để trong hàm
    model = SentenceTransformer(EMBEDDING_MODEL, device="cpu")
    model.max_seq_length = MAX_SEQ_LENGTH
    return model


def embed_documents(texts: list[str], show_progress: bool = True) -> np.ndarray:
    """Embed danh sách chunk. Trả về mảng (số đoạn, 1024), mỗi hàng đã chuẩn hóa độ dài = 1."""
    return get_model().encode(texts, batch_size=BATCH_SIZE, normalize_embeddings=True,
                              show_progress_bar=show_progress, convert_to_numpy=True)


def embed_query(text: str) -> np.ndarray:
    """Embed 1 câu hỏi. Trả về vector (1024,)."""
    return embed_documents([text], show_progress=False)[0]


def count_tokens(text: str) -> int:
    """Số token của đoạn văn theo tokenizer của model (để kiểm tra có bị cắt cụt không)."""
    return len(get_model().tokenizer(text, add_special_tokens=True)["input_ids"])


def main() -> None:
    """Kiểm tra model: tốc độ, độ dài token, và thử tìm kiếm vài câu hỏi trên 325 chunk."""
    import json
    from src.config import PROCESSED_DIR

    chunks = [json.loads(line) for line in open(PROCESSED_DIR / "03_chunks.jsonl", encoding="utf-8")]
    texts = [c["text"] for c in chunks]

    t0 = time.perf_counter()
    model = get_model()
    print(f"Model: {EMBEDDING_MODEL} | số chiều: {model.get_embedding_dimension()} "
          f"| nạp mất {time.perf_counter() - t0:.1f}s")

    tokens = [count_tokens(t) for t in texts]
    over = sum(n > MAX_SEQ_LENGTH for n in tokens)
    print(f"Token mỗi chunk: nhỏ nhất {min(tokens)}, trung bình {sum(tokens) // len(tokens)}, "
          f"lớn nhất {max(tokens)} | vượt {MAX_SEQ_LENGTH} (bị cắt cụt): {over}")

    t0 = time.perf_counter()
    vecs = embed_documents(texts)
    dt = time.perf_counter() - t0
    print(f"Embed {len(texts)} chunk: {dt:.1f}s ({dt / len(texts) * 1000:.0f} ms/chunk) | "
          f"shape {vecs.shape} | độ dài vector ~ {np.linalg.norm(vecs[0]):.3f}")

    questions = [
        "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?",
        "Ô tô vượt đèn đỏ bị phạt thế nào?",
        "Lái xe máy sau khi uống rượu bia bị xử phạt ra sao?",
        "Đi xe đạp dàn hàng ngang bị phạt không?",
        "Thủ tục ly hôn cần giấy tờ gì?",          # ngoài phạm vi: điểm phải thấp hơn hẳn
    ]
    print("\nThử tìm kiếm (top 3, điểm cosine):")
    for q in questions:
        t0 = time.perf_counter()
        qv = embed_query(q)
        ms = (time.perf_counter() - t0) * 1000
        scores = vecs @ qv                         # cosine vì đã chuẩn hóa
        top = np.argsort(-scores)[:3]
        print(f"\n  ? {q}  ({ms:.0f} ms)")
        for i in top:
            c = chunks[i]
            print(f"    {scores[i]:.3f}  {c['chunk_id']}  {c['tu']} -> {c['den']}")


if __name__ == "__main__":
    main()
