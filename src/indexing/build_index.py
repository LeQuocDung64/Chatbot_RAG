# Bước 1.6: lưu chunk + vector + metadata vào ChromaDB trên đĩa (thư mục vectorstore/).
# index trên đĩa embed 325 chunk mất ~150 giây. Làm 1 lần, lưu lại; khi chatbot
# khởi động chỉ việc mở index (dưới 1 giây) rồi embed câu hỏi (~0,1 giây).
# Mỗi lần chạy sẽ XÓA collection cũ rồi tạo lại từ đầu -> index luôn khớp với file Word hiện tại.
import hashlib
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from src.config import EMBEDDING_MODEL, ROOT_DIR, VECTORSTORE_DIR
from src.indexing.embedder import embed_documents, embed_query
from src.ingest.chunker import CHUNK_OVERLAP, CHUNK_SIZE, block_line, check, make_chunks
from src.ingest.cleaner import clean_blocks
from src.ingest.loader import SOURCE_DOCX, load_docx
from src.ingest.structure import KHOAN_RE, tag_blocks

COLLECTION_NAME = "nd168_char1000"
ADD_BATCH = 100   # số chunk gửi vào Chroma mỗi lần


# Mở, tạo DB ChromaDB trong thư mục vectorstore/
def get_client():
    import chromadb
    from chromadb.config import Settings
    VECTORSTORE_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(VECTORSTORE_DIR),
                                     settings=Settings(anonymized_telemetry=False))


# Mở collection đã build; báo lỗi nếu chưa build hoặc khác embedding model
def get_collection(name: str = COLLECTION_NAME):
    client = get_client()
    try:
        col = client.get_collection(name)
    except Exception as e:  # Chroma báo NotFoundError nếu chưa có collection
        raise RuntimeError(f"Chưa có index '{name}'. Chạy: python -m src.indexing.build_index") from e
    built_model = (col.metadata or {}).get("embedding_model")
    if built_model and built_model != EMBEDDING_MODEL:
        raise RuntimeError(f"Index build bằng model '{built_model}' nhưng đang dùng '{EMBEDDING_MODEL}'. "
                           "Build lại: python -m src.indexing.build_index")
    return col


# Phát hiện index cũ: lưu hash SHA-256 của file luật + code vào metadata collection;
# lúc mở index, tính lại và so sánh.
CODE_FILES = ["src/ingest/loader.py", "src/ingest/cleaner.py", "src/ingest/structure.py",
              "src/ingest/chunker.py", "src/indexing/build_index.py"]


# Tính mã SHA-256 của 1 file 
def sha256_file(path: Path) -> str:
    # Hash file nhị phân 
    return hashlib.sha256(path.read_bytes()).hexdigest()


# Tính mã SHA-256 chung của các file code xử lý dữ liệu (bỏ khác biệt CRLF/LF)
def sha256_code(files=CODE_FILES) -> str:
    # Hash chung các file code. Đổi \\r\\n -> \\n trước khi hash
    h = hashlib.sha256()
    for f in files:
        h.update(f.encode())
        h.update((ROOT_DIR / f).read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8"))
    return h.hexdigest()


# Gom (file luật + code) lưu vào metadata của index
def fingerprint() -> dict:
    return {"docx_sha256": sha256_file(SOURCE_DOCX), "code_sha256": sha256_code()}


# So sánh trong index với hiện tại; trả về lý do index đã cũ (rỗng = còn mới)
def stale_reasons(meta: dict) -> list[str]:
    # So metadata của index với file luật + code hiện tại. Trả về danh sách lý do (rỗng = index còn mới).
    reasons = []
    if "docx_sha256" not in meta or "code_sha256" not in meta:
        return ["index tạo bằng phiên bản cũ, chưa có dấu vân tay"]
    if SOURCE_DOCX.exists():
        if sha256_file(SOURCE_DOCX) != meta["docx_sha256"]:
            reasons.append(f"file luật {SOURCE_DOCX.name} đã thay đổi sau lần build {meta.get('built_at', '?')}")
    # Không có file luật -> không kiểm được, bỏ qua.
    if all((ROOT_DIR / f).exists() for f in CODE_FILES) and sha256_code() != meta["code_sha256"]:
        reasons.append("code xử lý dữ liệu (loader/cleaner/structure/chunker/build_index) đã thay đổi")
    return reasons


# Lập bảng tra (Điều, khoản) -> dòng mở đầu khoản (chứa mức phạt)
def khoan_leads(blocks) -> dict:
    # Luật xử phạt viết kiểu "câu dẫn + danh sách điểm": MỨC PHẠT nằm ở câu dẫn khoản,
    # HÀNH VI nằm ở điểm.
    leads = {}
    for b in blocks:
        if b.dieu is not None and b.khoan and not b.trich_dan and KHOAN_RE.match(b.text):
            leads.setdefault((b.dieu, b.khoan), b)
    return leads


# Tìm câu dẫn khoản cho chunk bắt đầu giữa khoản; trả về (vị trí, nguyên văn) hoặc rỗng
def cau_dan_for(chunk, by_index: dict, leads: dict) -> tuple[str, str]:
    first = by_index[chunk.block_index[0]]
    lead = leads.get((first.dieu, first.khoan))
    if lead is None or lead is first:
        return "", ""
    line = block_line(lead)
    if line in chunk.text:
        return "", ""
    return f"khoản {lead.khoan} Điều {lead.dieu}", line


# Đổi metadata của chunk -> dạng Chroma nhận được (list/dict -> chuỗi JSON)
def to_metadata(chunk, cau_dan: tuple[str, str] = ("", "")) -> dict:
    # Chroma chỉ nhận metadata kiểu str/int/float/bool (không None, không dict)
    d = asdict(chunk)
    return {
        # Bước 2.0: câu dẫn khoản (chỉ dùng khi ghép prompt và hiển thị, KHÔNG embed)
        "cau_dan_vi_tri": cau_dan[0],
        "cau_dan": cau_dan[1],
        "source": d["source"],
        "tu": d["tu"],
        "den": d["den"],
        "chuong": d["chuong"] or "",
        "dieu": json.dumps(d["dieu"]),                   
        "dieu_dau": d["dieu"][0] if d["dieu"] else 0,
        "tieu_de_dieu": json.dumps(d["tieu_de_dieu"], ensure_ascii=False),
        "sua_doi": json.dumps(d["sua_doi"], ensure_ascii=False),
        "co_sua_doi": bool(d["sua_doi"]),
        "co_trich_dan": d["co_trich_dan"],
        "block_dau": d["block_index"][0],
        "block_cuoi": d["block_index"][-1],
        "so_ky_tu": d["so_ky_tu"],
    }


# Chạy lại toàn bộ pipeline, embed, xóa collection cũ và ghi collection mới vào Chroma
def build() -> tuple[list, np.ndarray, list, list]:
    fp = fingerprint()
    cleaned, _ = clean_blocks(load_docx())
    blocks = tag_blocks(cleaned)
    chunks = make_chunks(blocks)
    problems = check(chunks, blocks, CHUNK_SIZE)
    if problems:   # không build index từ chunk lỗi
        for p in problems:
            print("  !", p)
        sys.exit(1)
    print(f"Chunk: {len(chunks)} (size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP}) | kiểm tra chunk: đạt")

    by_index = {b.index: b for b in blocks}
    leads = khoan_leads(blocks)
    cau_dans = [cau_dan_for(c, by_index, leads) for c in chunks]
    print(f"Câu dẫn khoản: {len(leads)} khoản | chunk bắt đầu giữa khoản, được gắn câu dẫn: "
          f"{sum(bool(v) for v, _ in cau_dans)}")

    t0 = time.perf_counter()
    vecs = embed_documents([c.text for c in chunks])
    print(f"Embed xong: {vecs.shape} trong {time.perf_counter() - t0:.1f}s")

    client = get_client()
    if COLLECTION_NAME in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION_NAME)   # build lại sạch, không lẫn chunk cũ
    col = client.create_collection(
        COLLECTION_NAME,
        # Thêm thông tin build để biết index được tạo bằng model / cách cắt nào.
        metadata={"hnsw:space": "cosine", "embedding_model": EMBEDDING_MODEL,
                  "chunk_size": CHUNK_SIZE, "chunk_overlap": CHUNK_OVERLAP,
                  "so_chunk": len(chunks), "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                  **fp},   # bước 2.0b: hash file luật + code, đã tính TRƯỚC khi đọc file
    )
    for i in range(0, len(chunks), ADD_BATCH):
        part = chunks[i:i + ADD_BATCH]
        col.add(ids=[c.chunk_id for c in part],
                embeddings=vecs[i:i + ADD_BATCH].tolist(),
                documents=[c.text for c in part],
                metadatas=[to_metadata(c, cd) for c, cd in zip(part, cau_dans[i:i + ADD_BATCH])])
    print(f"Đã ghi {col.count()} chunk vào collection '{COLLECTION_NAME}' tại {VECTORSTORE_DIR}")
    return chunks, vecs, blocks, cau_dans


# Mở lại index từ đĩa và so với dữ liệu vừa tạo (số lượng, chữ, vector, metadata, kết quả tìm)
def verify(chunks: list, vecs: np.ndarray, blocks: list, cau_dans: list) -> list[str]:
    problems = []
    lines = {block_line(b) for b in blocks}
    stale = stale_reasons(get_collection().metadata)
    if stale:
        problems.append(f"index vừa build đã bị coi là cũ: {stale}")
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
        vt, cd = meta["cau_dan_vi_tri"], meta["cau_dan"]
        if (vt, cd) != cau_dans[k]:
            problems.append(f"{c.chunk_id}: câu dẫn đọc lại không khớp")
        if cd and (cd not in lines or not cd.startswith(vt.split()[1] + ".")):
            problems.append(f"{c.chunk_id}: câu dẫn không phải nguyên văn khối luật / sai số khoản")

    # 2) Top 5 tìm qua Chroma phải trùng với tính tay (vecs @ q).
    for q in ["Xe máy không đội mũ bảo hiểm phạt bao nhiêu?", "Ô tô vượt đèn đỏ bị phạt thế nào?"]:
        qv = embed_query(q)
        exact = [chunks[i].chunk_id for i in np.argsort(-(vecs @ qv))[:5]]
        res = col.query(query_embeddings=[qv.tolist()], n_results=5)
        if res["ids"][0] != exact:
            problems.append(f"top 5 của Chroma {res['ids'][0]} khác tính tay {exact} cho: {q}")
    return problems


# Chạy bước 1.6: build index, kiểm tra, thử 1 truy vấn
def main() -> None:
    chunks, vecs, blocks, cau_dans = build()
    problems = verify(chunks, vecs, blocks, cau_dans)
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
