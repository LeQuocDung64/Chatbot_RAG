# Bước 3.2: API FastAPI cho chatbot. Chạy: python -X utf8 -m src.api.main  (Swagger: http://127.0.0.1:8000/docs)
import time

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from src.api.schemas import AskRequest, AskResponse, Health, Latency, Retrieved, Source
from src.config import EMBEDDING_MODEL, GEMINI_MODEL
from src.indexing.build_index import COLLECTION_NAME, stale_reasons
from src.rag.pipeline import ask, collection


# JSON trả về ghi rõ charset=utf-8: client cũ (PowerShell 5.1) không tự đoán sai bảng mã tiếng Việt
class UTF8JSONResponse(JSONResponse):
    media_type = "application/json; charset=utf-8"


app = FastAPI(title="Chatbot luật xử phạt giao thông đường bộ",
              description="RAG trên Nghị định 168/2024/NĐ-CP (hợp nhất NĐ 238/2026): trả lời kèm trích dẫn "
                          "điểm/khoản/Điều và nguyên văn luật; không có trong văn bản thì từ chối.",
              version="0.3.0", default_response_class=UTF8JSONResponse)


# Kiểm tra server sống, index mở được, có bao nhiêu chunk, có cũ không
@app.get("/health", response_model=Health)
def health() -> Health:
    col = collection()
    return Health(status="ok", embedding_model=EMBEDDING_MODEL, gemini_model=GEMINI_MODEL,
                  collection=COLLECTION_NAME, chunks=col.count(), index_stale=stale_reasons(col.metadata or {}))


# Hỏi 1 câu. Hàm thường (def, không async): FastAPI chạy trong thread riêng nên embed / gọi Gemini không chặn server
@app.post("/ask", response_model=AskResponse)
def ask_endpoint(req: AskRequest) -> AskResponse:
    t0 = time.perf_counter()
    a = ask(req.question, req.top_k)
    total = round((time.perf_counter() - t0) * 1000)
    return AskResponse(
        question=a.question, answer=a.answer, refused=a.refused, citations=a.citations,
        sources=[Source(**s) for s in a.sources],
        retrieved=[Retrieved(chunk_id=h.chunk_id, score=round(h.score, 4), tu=h.tu, den=h.den,
                             used=h.chunk_id in a.used) for h in a.hits],
        llm_skipped=a.llm_skipped, not_found=a.not_found, unverified=a.unverified, blocked=a.blocked,
        latency_ms=Latency(retrieve_ms=a.timings["retrieve_ms"], llm_ms=a.timings["llm_ms"], total_ms=total))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
