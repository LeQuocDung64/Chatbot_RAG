# Bước 3.1: khuôn dữ liệu vào / ra của API (FastAPI dùng để kiểm tra request và sinh tài liệu Swagger /docs)
from pydantic import BaseModel, Field, field_validator

from src.rag.pipeline import TOP_K


# Câu hỏi gửi lên POST /ask
class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500,
                          examples=["Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"])
    top_k: int = Field(TOP_K, ge=1, le=10, description="Số đoạn luật đưa cho Gemini")

    # Bỏ khoảng trắng thừa; câu hỏi chỉ toàn dấu cách -> lỗi 422
    @field_validator("question")
    @classmethod
    def strip_question(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("Câu hỏi quá ngắn")
        return v


# Nguyên văn luật của 1 vị trí được trích (lấy thẳng từ văn bản, không qua Gemini)
class Source(BaseModel):
    vi_tri: str = Field(examples=["điểm h khoản 2 Điều 7"])
    van_ban: str = Field(examples=["Nghị định 168/2024/NĐ-CP"])
    cau_dan: list[str] = Field(default_factory=list, description="Câu dẫn khoản (mức phạt) nếu vị trí là điểm")
    noi_dung: list[str] = Field(default_factory=list)
    sua_doi: list[dict] = Field(default_factory=list, description="Ghi chú sửa đổi / bổ sung / bãi bỏ")
    hieu_luc: list[dict] = Field(default_factory=list, description="Hiệu lực riêng (Điều 53)")
    chuyen_tiep: dict = Field(default_factory=dict, description="Điều 21 NĐ 238 nếu vị trí bị NĐ 238 sửa")
    truoc_sua_doi: dict = Field(default_factory=dict, description="Nguyên văn bản gốc NĐ 168 (câu hỏi có thời điểm)")


# 1 đoạn luật tìm được (để giao diện hiện "nguồn đã dùng")
class Retrieved(BaseModel):
    chunk_id: str
    score: float
    tu: str
    den: str
    used: bool = Field(description="Gemini nói đã dùng đoạn này")


# Thời gian xử lý (mili giây)
class Latency(BaseModel):
    retrieve_ms: int
    llm_ms: int
    total_ms: int


# Kết quả của POST /ask
class AskResponse(BaseModel):
    question: str
    answer: str
    refused: bool = Field(description="True: câu trả lời là câu từ chối cố định")
    citations: list[str]
    sources: list[Source]
    retrieved: list[Retrieved]
    llm_skipped: bool = Field(description="True: dưới ngưỡng liên quan, không gọi Gemini")
    not_found: list[str] = Field(description="Trích dẫn không tra được nguyên văn")
    unverified: list[str] = Field(description="Trích dẫn không nằm trong đoạn luật đã tìm (cảnh báo)")
    blocked: list[str] = Field(description="Vị trí bịa đã bị chặn (câu trả lời đã đổi thành từ chối)")
    latency_ms: Latency


# Kết quả của GET /health
class Health(BaseModel):
    status: str = Field(examples=["ok"])
    embedding_model: str
    gemini_model: str
    collection: str
    chunks: int
    index_stale: list[str] = Field(description="Lý do index có thể đã cũ (rỗng = khớp dữ liệu và code hiện tại)")


# Nội dung lỗi trả về (trong trường "detail")
class ErrorDetail(BaseModel):
    kind: str = Field(examples=["overloaded"])
    message: str
