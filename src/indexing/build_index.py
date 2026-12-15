"""Bước 1.6: lưu chunk + vector + metadata vào ChromaDB trên đĩa (thư mục vectorstore/).

Chạy từ thư mục gốc project (mất ~2-3 phút vì phải embed lại 325 chunk trên CPU):
    python -m src.indexing.build_index

Vì sao cần index trên đĩa: embed 325 chunk mất ~150 giây. Làm 1 lần, lưu lại; khi chatbot
khởi động chỉ việc mở index (dưới 1 giây) rồi embed câu hỏi (~0,1 giây).

Cách làm: gọi thẳng thư viện chromadb (không qua LangChain) để
  - tự kiểm soát vector (dùng đúng hàm embed_documents ở bước 1.5),
  - lấy được điểm cosine thật -> giai đoạn 2 dùng làm ngưỡng "không có thông tin".

Mỗi lần chạy sẽ XÓA collection cũ rồi tạo lại từ đầu -> index luôn khớp với file Word hiện tại.
"""
import json
import sys
import time
from dataclasses import asdict

import numpy as np

from src.config import EMBEDDING_MODEL, VECTORSTORE_DIR
from src.indexing.embedder import embed_documents, embed_query
from src.ingest.chunker import CHUNK_OVERLAP, CHUNK_SIZE, check, make_chunks
from src.ingest.cleaner import clean_blocks
from src.ingest.loader import load_docx
from src.ingest.structure import tag_blocks

# Tên collection ghi rõ cách cắt chunk: giai đoạn 6 sẽ có thêm collection "chunk theo Điều"
# để so sánh trước/sau mà không ghi đè lên nhau.
COLLECTION_NAME = "nd168_char1000"
ADD_BATCH = 100   # số chunk gửi vào Chroma mỗi lần (Chroma có giới hạn kích thước 1 lần add)


def get_client():
    """Mở (hoặc tạo) database Chroma lưu trong thư mục vectorstore/."""
    import chromadb
    from chromadb.config import Settings
    VECTORSTORE_DIR.mkdir(parents=True, exist_ok=True)
    # Tắt gửi thống kê ẩn danh của Chroma ra ngoài.
    return chromadb.PersistentClient(path=str(VECTORSTORE_DIR),
                                     settings=Settings(anonymized_telemetry=False))


def get_collection(name: str = COLLECTION_NAME):
    """Mở collection đã build (dùng ở bước 1.7). Báo lỗi dễ hiểu nếu chưa build."""
    client = get_client()
    try:
        return client.get_collection(name)
    except Exception as e:  # Chroma báo NotFoundError khi chưa có collection
        raise RuntimeError(f"Chưa có index '{name}'. Chạy: python -m src.indexing.build_index") from e


def to_metadata(chunk) -> dict:
    """Chroma chỉ nhận metadata kiểu str/int/float/bool (không None, không dict)
    -> đổi list/dict sang chuỗi JSON, None sang chuỗi rỗng. Đọc lại bằng json.loads."""
    d = asdict(chunk)
    return {
        "source": d["source"],
        "tu": d["tu"],
        "den": d["den"],
        "chuong": d["chuong"] or "",
        "dieu": json.dumps(d["dieu"]),                                  # "[6, 7]"
        "dieu_dau": d["dieu"][0] if d["dieu"] else 0,                   # số nguyên -> lọc được bằng where
        "tieu_de_dieu": json.dumps(d["tieu_de_dieu"], ensure_ascii=False),
        "sua_doi": json.dumps(d["sua_doi"], ensure_ascii=False),
        "co_sua_doi": bool(d["sua_doi"]),
        "co_trich_dan": d["co_trich_dan"],
        "block_dau": d["block_index"][0],
        "block_cuoi": d["block_index"][-1],
        "so_ky_tu": d["so_ky_tu"],
    }


def build() -> tuple[list, np.ndarray]:
    """Chạy lại toàn bộ pipeline trong bộ nhớ -> embed -> ghi vào Chroma."""
    cleaned, _ = clean_blocks(load_docx())
    blocks = tag_blocks(cleaned)
    chunks = make_chunks(blocks)
    problems = check(chunks, blocks, CHUNK_SIZE)
    if problems:   # không build index từ chunk lỗi
        for p in problems:
            print("  !", p)
        sys.exit(1)
    print(f"Chunk: {len(chunks)} (size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP}) | kiểm tra chunk: đạt")

    t0 = time.perf_counter()
    vecs = embed_documents([c.text for c in chunks])
    print(f"Embed xong: {vecs.shape} trong {time.perf_counter() - t0:.1f}s")

    client = get_client()
    if COLLECTION_NAME in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION_NAME)   # build lại sạch, không lẫn chunk cũ
    col = client.create_collection(
        COLLECTION_NAME,
        # "cosine": Chroma trả về distance = 1 - cosine -> điểm = 1 - distance.
        # Thêm thông tin build để sau này biết index được tạo bằng model / cách cắt nào.
        metadata={"hnsw:space": "cosine", "embedding_model": EMBEDDING_MODEL,
                  "chunk_size": CHUNK_SIZE, "chunk_overlap": CHUNK_OVERLAP,
                  "so_chunk": len(chunks), "built_at": time.strftime("%Y-%m-%d %H:%M:%S")},
    )
    for i in range(0, len(chunks), ADD_BATCH):
        part = chunks[i:i + ADD_BATCH]
        col.add(ids=[c.chunk_id for c in part],
                embeddings=vecs[i:i + ADD_BATCH].tolist(),
                documents=[c.text for c in part],
                metadatas=[to_metadata(c) for c in part])
    print(f"Đã ghi {col.count()} chunk vào collection '{COLLECTION_NAME}' tại {VECTORSTORE_DIR}")
    return chunks, vecs


def verify(chunks: list, vecs: np.ndarray) -> list[str]:
    """Mở lại index từ đĩa (như chatbot sẽ làm) và so với dữ liệu vừa tạo."""
    problems = []
    col = get_collection()

    # 1) Đủ số lượng, đúng id, text không bị đổi 1 ký tự nào, vector giữ nguyên.
    if col.count() != len(chunks):
        problems.append(f"số chunk trong index {col.count()} != {len(chunks)}")
    got = col.get(ids=[c.chunk_id for c in chunks], include=["documents", "embeddings", "metadatas"])
    by_id = {i: (d, e, m) for i, d, e, m in zip(got["ids"], got["documents"],
                                                got["embeddings"], got["metadatas"])}
    for k, c in enumerate(chunks):
        if c.chunk_id not in by_id:
            problems.append(f"thiếu {c.chunk_id}")
            continue
        doc, emb, meta = by_id[c.chunk_id]
        if doc != c.text:
            problems.append(f"{c.chunk_id}: text trong index khác text gốc")
        if not np.allclose(emb, vecs[k], atol=1e-6):
            problems.append(f"{c.chunk_id}: vector trong index khác vector vừa embed")
        if json.loads(meta["dieu"]) != c.dieu or json.loads(meta["sua_doi"]) != c.sua_doi:
            problems.append(f"{c.chunk_id}: metadata đọc lại không khớp")

    # 2) Tìm kiếm qua Chroma (HNSW, tìm gần đúng) phải ra cùng kết quả với tính tay (chính xác).
    for q in ["Xe máy không đội mũ bảo hiểm phạt bao nhiêu?", "Ô tô vượt đèn đỏ bị phạt thế nào?"]:
        qv = embed_query(q)
        exact = [chunks[i].chunk_id for i in np.argsort(-(vecs @ qv))[:5]]
        res = col.query(query_embeddings=[qv.tolist()], n_results=5)
        if res["ids"][0] != exact:
            problems.append(f"top 5 của Chroma {res['ids'][0]} khác tính tay {exact} cho: {q}")
    return problems


def main() -> None:
    chunks, vecs = build()
    problems = verify(chunks, vecs)
    print(f"\nKiểm tra mở lại index từ đĩa: {'đạt' if not problems else 'LỖI'}")
    for p in problems:
        print("  !", p)
    if problems:
        sys.exit(1)

    col = get_collection()
    print(f"Thông tin collection: {col.metadata}")
    q = "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"
    res = col.query(query_embeddings=[embed_query(q).tolist()], n_results=3,
                    include=["documents", "metadatas", "distances"])
    print(f"\nThử truy vấn qua Chroma: {q}")
    for cid, dist, meta, doc in zip(res["ids"][0], res["distances"][0], res["metadatas"][0],
                                    res["documents"][0]):
        print(f"  {1 - dist:.3f}  {cid}  {meta['tu']} -> {meta['den']}")
        print(f"         {doc[:120]}...")


if __name__ == "__main__":
    main()
