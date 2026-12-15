# Bước 1.7: pipeline RAG cơ bản = tìm chunk liên quan (retriever) + nhờ Gemini viết câu trả lời.
import json
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache

from src.config import GEMINI_API_KEY, GEMINI_MODEL
from src.indexing.build_index import get_collection, stale_reasons
from src.indexing.embedder import embed_query

TOP_K = 5   # số chunk đưa cho Gemini; 5 x ~850 ký tự ~ 4.000 ký tự ngữ cảnh, đủ mà không loãng

# Lời dặn hệ thống (system instruction) cho Gemini
SYSTEM_PROMPT = """Bạn là trợ lý tra cứu xử phạt vi phạm hành chính về giao thông đường bộ tại Việt Nam.
Quy tắc:
1. CHỈ dựa vào các TÀI LIỆU được cung cấp trong câu hỏi. Không dùng hiểu biết bên ngoài.
2. Nếu tài liệu không chứa câu trả lời, trả lời đúng một câu: "Không có thông tin trong văn bản được cung cấp."
3. Khi nêu mức phạt, ghi rõ điểm, khoản, Điều và tên văn bản, ví dụ: (điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP).
4. Chú ý loại phương tiện: mỗi Điều áp dụng cho một loại xe (xem tiêu đề Điều trong tài liệu).
   Mức phạt của một điểm nằm ở câu dẫn của khoản chứa điểm đó (dòng "Câu dẫn khoản ..." hoặc dòng mở đầu khoản).
5. Trả lời ngắn gọn bằng tiếng Việt."""


# Mã loại sửa đổi trong metadata -> chữ đọc được
LOAI_TEXT = {"sua_doi": "sửa đổi, bổ sung", "bo_sung": "bổ sung", "bai_bo": "bãi bỏ"}


# Dữ liệu 1 chunk tìm được: điểm cosine, chữ, vị trí, tiêu đề Điều, sửa đổi, câu dẫn khoản
@dataclass
class Hit:
    chunk_id: str
    score: float
    text: str
    tu: str 
    den: str
    source: str
    tieu_de_dieu: dict 
    sua_doi: list
    cau_dan_vi_tri: str = ""
    cau_dan: str = ""

# câu trả lời, các chunk đã dùng, thời gian từng bước
@dataclass
class Answer:
    question: str
    answer: str
    hits: list
    timings: dict = field(default_factory=dict) 


# Mở index 1 lần và cảnh báo nếu index đã cũ
@lru_cache(maxsize=1)
def collection():
    col = get_collection()
    for r in stale_reasons(col.metadata or {}):
        print(f"⚠ Index có thể đã cũ: {r}. Build lại: python -X utf8 -m src.indexing.build_index",
              file=sys.stderr)
    return col


# Tìm k chunk gần câu hỏi nhất trong Chroma (Retrieve)
def retrieve(question: str, k: int = TOP_K) -> list[Hit]:
    res = collection().query(query_embeddings=[embed_query(question).tolist()], n_results=k,
                                 include=["documents", "metadatas", "distances"])
    hits = []
    for cid, dist, meta, doc in zip(res["ids"][0], res["distances"][0], res["metadatas"][0],
                                    res["documents"][0]):
        hits.append(Hit(chunk_id=cid, score=1 - dist, text=doc, tu=meta["tu"], den=meta["den"],
                        source=meta["source"],
                        tieu_de_dieu=json.loads(meta["tieu_de_dieu"]),     # metadata lưu dạng JSON (bước 1.6)
                        sua_doi=json.loads(meta["sua_doi"]),
                        cau_dan_vi_tri=meta.get("cau_dan_vi_tri", ""),   # index cũ (1.6) chưa có
                        cau_dan=meta.get("cau_dan", "")))
    return hits


# Ghép các chunk thành TÀI LIỆU [1..k] kèm vị trí, tiêu đề Điều, câu dẫn khoản (Augment)
def build_prompt(question: str, hits: list[Hit]) -> str:
    parts = []
    for i, h in enumerate(hits, 1):
        titles = "; ".join(f"Điều {d}. {t}" for d, t in h.tieu_de_dieu.items())
        notes = "".join(f"\n(Ghi chú: {n['vi_tri']} được {LOAI_TEXT.get(n['loai'], n['loai'])} bởi {n['can_cu']})"
                        for n in h.sua_doi)
        # Bước 2.0: chunk bắt đầu giữa khoản -> thêm câu dẫn khoản (mức phạt) trước nội dung.
        lead = f"Câu dẫn {h.cau_dan_vi_tri}: {h.cau_dan}\n" if h.cau_dan else ""
        parts.append(f"TÀI LIỆU [{i}]\nVăn bản: {h.source}\nVị trí: từ {h.tu} đến {h.den}\n"
                     f"Thuộc: {titles}\n{lead}Nội dung:\n{h.text}{notes}")
    context = "\n\n".join(parts)
    return f"{context}\n\nCÂU HỎI: {question}"


# Tạo client Gemini 1 lần
@lru_cache(maxsize=1)
def get_client():
    from google import genai
    if not GEMINI_API_KEY or GEMINI_API_KEY.startswith("dien_key"):
        raise RuntimeError("Chưa có GEMINI_API_KEY trong file .env")
    return genai.Client(api_key=GEMINI_API_KEY)


# Gửi prompt cho Gemini và lấy câu trả lời
def generate(prompt: str) -> str:
    from google.genai import types
    resp = get_client().models.generate_content(
        model=GEMINI_MODEL, contents=prompt,
        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0.0),
    )
    return (resp.text or "").strip()


# Chạy trọn pipeline cho 1 câu hỏi: tìm -> ghép prompt -> Gemini, đo thời gian
def ask(question: str, k: int = TOP_K) -> Answer:
    t0 = time.perf_counter()
    hits = retrieve(question, k)
    t1 = time.perf_counter()
    prompt = build_prompt(question, hits)
    answer = generate(prompt)
    t2 = time.perf_counter()
    return Answer(question, answer, hits,
                  {"retrieve_ms": round((t1 - t0) * 1000), "llm_ms": round((t2 - t1) * 1000),
                   "prompt_chars": len(prompt)})
