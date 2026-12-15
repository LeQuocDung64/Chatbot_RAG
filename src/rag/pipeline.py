"""Bước 1.7: pipeline RAG cơ bản = tìm chunk liên quan (retriever) + nhờ Gemini viết câu trả lời.

    câu hỏi ──embed_query──> vector ──Chroma──> top-k chunk (kèm điểm cosine)
            ──build_prompt──> prompt có "tài liệu" đánh số [1]..[k] ──Gemini──> câu trả lời

Đây là bản CƠ BẢN của giai đoạn 1. Giai đoạn 2 sẽ thêm: ngưỡng điểm để từ chối,
bắt buộc trích dẫn đúng Điều/khoản/điểm, quy tắc chuyển tiếp của NĐ 238 (Điều 21), kiểm tra đầu ra.

Dùng thử: python -m scripts.ask_cli "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"
"""
import json
import time
from dataclasses import dataclass, field
from functools import lru_cache

from src.config import GEMINI_API_KEY, GEMINI_MODEL
from src.indexing.build_index import get_collection
from src.indexing.embedder import embed_query

TOP_K = 5   # số chunk đưa cho Gemini; 5 x ~850 ký tự ~ 4.000 ký tự ngữ cảnh, đủ mà không loãng

# Lời dặn hệ thống (system instruction): Gemini đọc trước mọi câu hỏi.
# Bản cơ bản: chỉ dựa vào tài liệu, nói "không có thông tin" khi không thấy, ghi Điều/khoản/điểm.
SYSTEM_PROMPT = """Bạn là trợ lý tra cứu xử phạt vi phạm hành chính về giao thông đường bộ tại Việt Nam.
Quy tắc:
1. CHỈ dựa vào các TÀI LIỆU được cung cấp trong câu hỏi. Không dùng hiểu biết bên ngoài.
2. Nếu tài liệu không chứa câu trả lời, trả lời đúng một câu: "Không có thông tin trong văn bản được cung cấp."
3. Khi nêu mức phạt, ghi rõ điểm, khoản, Điều và tên văn bản, ví dụ: (điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP).
4. Chú ý loại phương tiện: mỗi Điều áp dụng cho một loại xe (xem tiêu đề Điều trong tài liệu).
5. Trả lời ngắn gọn bằng tiếng Việt."""


# Mã loại sửa đổi trong metadata (bước 1.3) -> chữ đọc được
LOAI_TEXT = {"sua_doi": "sửa đổi, bổ sung", "bo_sung": "bổ sung", "bai_bo": "bãi bỏ"}


@dataclass
class Hit:
    """1 chunk tìm được."""
    chunk_id: str
    score: float          # cosine similarity, càng gần 1 càng giống câu hỏi
    text: str
    tu: str               # vị trí bắt đầu, ví dụ "điểm h khoản 2 Điều 7"
    den: str              # vị trí kết thúc
    source: str
    tieu_de_dieu: dict    # {"7": "Xử phạt người điều khiển xe mô tô, ..."}
    sua_doi: list         # các chỗ được NĐ 238 sửa đổi / bổ sung / bãi bỏ trong chunk


@dataclass
class Answer:
    question: str
    answer: str
    hits: list
    timings: dict = field(default_factory=dict)   # ms cho từng bước, dùng lại ở giai đoạn 7 (latency)


@lru_cache(maxsize=1)
def collection():
    """Mở index 1 lần (~1-2 s), các câu hỏi sau dùng lại."""
    return get_collection()


def retrieve(question: str, k: int = TOP_K) -> list[Hit]:
    """Embed câu hỏi rồi lấy k chunk gần nhất từ Chroma."""
    res = collection().query(query_embeddings=[embed_query(question).tolist()], n_results=k,
                                 include=["documents", "metadatas", "distances"])
    hits = []
    for cid, dist, meta, doc in zip(res["ids"][0], res["distances"][0], res["metadatas"][0],
                                    res["documents"][0]):
        hits.append(Hit(chunk_id=cid, score=1 - dist, text=doc, tu=meta["tu"], den=meta["den"],
                        source=meta["source"],
                        tieu_de_dieu=json.loads(meta["tieu_de_dieu"]),     # metadata lưu dạng JSON (bước 1.6)
                        sua_doi=json.loads(meta["sua_doi"])))
    return hits


def build_prompt(question: str, hits: list[Hit]) -> str:
    """Ghép các chunk thành TÀI LIỆU [1]..[k]. Mỗi tài liệu ghi kèm vị trí và tiêu đề Điều,
    vì chunk cắt giữa Điều không tự chứa tiêu đề (loại xe) - đã thấy ở bước 1.5."""
    parts = []
    for i, h in enumerate(hits, 1):
        titles = "; ".join(f"Điều {d}. {t}" for d, t in h.tieu_de_dieu.items())
        notes = "".join(f"\n(Ghi chú: {n['vi_tri']} được {LOAI_TEXT.get(n['loai'], n['loai'])} bởi {n['can_cu']})"
                        for n in h.sua_doi)
        parts.append(f"TÀI LIỆU [{i}]\nVăn bản: {h.source}\nVị trí: từ {h.tu} đến {h.den}\n"
                     f"Thuộc: {titles}\nNội dung:\n{h.text}{notes}")
    context = "\n\n".join(parts)
    return f"{context}\n\nCÂU HỎI: {question}"


@lru_cache(maxsize=1)
def get_client():
    """Tạo client Gemini 1 lần. Báo lỗi rõ ràng nếu chưa có key (không in key ra)."""
    from google import genai
    if not GEMINI_API_KEY or GEMINI_API_KEY.startswith("dien_key"):
        raise RuntimeError("Chưa có GEMINI_API_KEY trong file .env")
    return genai.Client(api_key=GEMINI_API_KEY)


def generate(prompt: str) -> str:
    """Gọi Gemini. temperature=0: câu trả lời ổn định, ít "sáng tạo" (điều ta muốn khi tra luật)."""
    from google.genai import types
    resp = get_client().models.generate_content(
        model=GEMINI_MODEL, contents=prompt,
        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0.0),
    )
    return (resp.text or "").strip()


def ask(question: str, k: int = TOP_K) -> Answer:
    """Toàn bộ pipeline cho 1 câu hỏi, đo thời gian từng bước."""
    t0 = time.perf_counter()
    hits = retrieve(question, k)
    t1 = time.perf_counter()
    prompt = build_prompt(question, hits)
    answer = generate(prompt)
    t2 = time.perf_counter()
    return Answer(question, answer, hits,
                  {"retrieve_ms": round((t1 - t0) * 1000), "llm_ms": round((t2 - t1) * 1000),
                   "prompt_chars": len(prompt)})
