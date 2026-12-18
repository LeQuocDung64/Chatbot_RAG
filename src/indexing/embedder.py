# Bước 1.5: biến văn bản thành vector bằng bge-m3 (chạy trên CPU của máy).
import time
from functools import lru_cache

import numpy as np

from src.config import EMBEDDING_MODEL

# Chunk dài nhất ~1000 ký tự tiếng Việt, khoảng 300-450 token -> khoảng 512 là đủ, nhanh hơn để 8192.
MAX_SEQ_LENGTH = 512
BATCH_SIZE = 8         # số đoạn embed cùng lúc; CPU thì nhỏ cho đỡ tốn RAM

# Nạp model bge-m3
@lru_cache(maxsize=1)
def get_model():
    from sentence_transformers import SentenceTransformer   # import chậm, nên để trong hàm
    model = SentenceTransformer(EMBEDDING_MODEL, device="cpu")
    model.max_seq_length = MAX_SEQ_LENGTH
    return model

# Biến danh sách đoạn văn thành vector 1024 chiều đã chuẩn hóa
def embed_documents(texts: list[str], show_progress: bool = True) -> np.ndarray:
    return get_model().encode(texts, batch_size=BATCH_SIZE, normalize_embeddings=True,
                              show_progress_bar=show_progress, convert_to_numpy=True)


# Biến 1 câu hỏi thành 1 vector
def embed_query(text: str) -> np.ndarray:
    return embed_documents([text], show_progress=False)[0]


# Đếm số token của đoạn văn (để biết có bị cắt cụt không)
def count_tokens(text: str) -> int:
    return len(get_model().tokenizer(text, add_special_tokens=True)["input_ids"])


# bước 1.5: đo tốc độ, số token, thử tìm kiếm 5 câu hỏi mẫu
def main() -> None:
    # Thử tìm kiếm vài câu hỏi / 325 chunk.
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
        scores = vecs @ qv
        top = np.argsort(-scores)[:3]
        print(f"\n  ? {q}  ({ms:.0f} ms)")
        for i in top:
            c = chunks[i]
            print(f"    {scores[i]:.3f}  {c['chunk_id']}  {c['tu']} -> {c['den']}")


if __name__ == "__main__":
    main()
