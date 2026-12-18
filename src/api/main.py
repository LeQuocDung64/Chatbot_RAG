# Bước 3.2-3.5: API FastAPI cho chatbot. Chạy: python -X utf8 -m src.api.main  (Swagger: http://127.0.0.1:8000/docs)
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from src.api.schemas import AskRequest, AskResponse, ErrorDetail, Health, Latency, Retrieved, Source
from src.config import EMBEDDING_MODEL, GEMINI_MODEL
from src.indexing.build_index import collection_name, stale_reasons
from src.indexing.embedder import get_model
from src.rag.pipeline import LLMError, ask, collection, gemini_key_set, law_text, law_text_old, retrieve, transition
from src.utils.logger import make_record, write_record


# JSON trả về ghi rõ charset=utf-8: client cũ (PowerShell 5.1) không tự đoán sai bảng mã tiếng Việt
class UTF8JSONResponse(JSONResponse):
    media_type = "application/json; charset=utf-8"


# Bước 3.3: nạp model + index + bảng nguyên văn MỘT lần khi server khởi động, không nạp lại ở mỗi request.
# Chưa build index -> lỗi ngay lúc khởi động (server không chạy), không đợi tới câu hỏi đầu tiên mới biết.
@asynccontextmanager
async def lifespan(app: FastAPI):
    t0 = time.perf_counter()
    get_model()                                # bge-m3 (~2,3 GB) vào RAM
    col = collection()                         # mở Chroma + cảnh báo nếu index cũ
    law_text(), law_text_old(), transition()   # bảng JSON trong vectorstore/
    retrieve("khởi động", 1)                   # chạy thử 1 lần: nạp BM25 / reranker (nếu bật), lần encode đầu luôn chậm hơn
    print(f"Đã nạp model + index ({col.count()} chunk) trong {time.perf_counter() - t0:.1f}s", flush=True)
    yield                                      # server nhận request từ đây; sau yield = lúc tắt server


app = FastAPI(title="Chatbot luật xử phạt giao thông đường bộ",
              description="RAG trên Nghị định 168/2024/NĐ-CP (hợp nhất NĐ 238/2026): trả lời kèm trích dẫn "
                          "điểm/khoản/Điều và nguyên văn luật; không có trong văn bản thì từ chối.",
              version="0.5.0", default_response_class=UTF8JSONResponse,
              lifespan=lifespan)


# Kiểm tra server sống, index mở được, có bao nhiêu chunk, có cũ không
@app.get("/health", response_model=Health, summary="Kiểm tra server và index")
def health() -> Health:
    col = collection()
    return Health(status="ok", embedding_model=EMBEDDING_MODEL, gemini_model=GEMINI_MODEL,
                  collection=collection_name(), chunks=col.count(), index_stale=stale_reasons(col.metadata or {}),
                  gemini_key=gemini_key_set())


# Bước 3.4: loại lỗi Gemini -> mã HTTP. Client biết nên thử lại (429/503/504) hay phải sửa cấu hình (500)
STATUS_BY_KIND = {"quota": 429, "overloaded": 503, "timeout": 504, "bad_output": 502, "config": 500}
ERRORS = {code: {"model": ErrorDetail, "description": f"Gemini lỗi: {kind}"} for kind, code in STATUS_BY_KIND.items()}


# Hỏi 1 câu. Hàm thường (def, không async): FastAPI chạy trong thread riêng nên embed / gọi Gemini không chặn server
@app.post("/ask", response_model=AskResponse, responses=ERRORS, summary="Hỏi về mức phạt giao thông",
          description="Trả lời kèm trích dẫn điểm/khoản/Điều và nguyên văn luật (`sources`). Không có trong văn bản → "
                      "`refused=true`. Câu hỏi có nhắc thời điểm (ví dụ \"tháng 3/2026\") → kèm quy định chuyển tiếp "
                      "và nguyên văn trước sửa đổi.")
def ask_endpoint(req: AskRequest):
    t0 = time.perf_counter()
    try:
        a = ask(req.question, req.top_k)
    except LLMError as e:  
        status = STATUS_BY_KIND.get(e.kind, 500)
        write_record(make_record(req.question, round((time.perf_counter() - t0) * 1000), status, error=e.kind))
        return UTF8JSONResponse(status_code=status,
                                content=ErrorDetail(kind=e.kind, message=str(e)).model_dump())
    total = round((time.perf_counter() - t0) * 1000)
    write_record(make_record(req.question, total, retrieve_ms=a.timings["retrieve_ms"], llm_ms=a.timings["llm_ms"],
                             refused=a.refused, llm_skipped=a.llm_skipped))   # bước 7.1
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
