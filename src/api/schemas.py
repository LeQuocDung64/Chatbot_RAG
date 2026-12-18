# Bước 3.1 (+ 3.5): khuôn dữ liệu vào / ra của API (FastAPI dùng để kiểm tra request và sinh tài liệu Swagger /docs)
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


# 3.5: 4 khuôn con dưới đây thay cho dict -> Swagger hiện đúng tên trường thay vì "additionalProp1"
# Ghi chú sửa đổi của 1 vị trí (lấy từ ghi chú "(Được sửa đổi ... bởi ...)" trong văn bản hợp nhất)
class AmendNote(BaseModel):
    loai: str = Field(examples=["sua_doi"], description="sua_doi | bo_sung | bai_bo")
    can_cu: str = Field(examples=["khoản 4 Điều 1 Nghị định số 238/2026/NĐ-CP"])


# Hiệu lực riêng của 1 điểm (Điều 53 NĐ 168)
class EffectRule(BaseModel):
    vi_tri: str = Field(examples=["điểm c khoản 2 Điều 6"])
    can_cu: str = Field(examples=["khoản 2 Điều 53"])
    tu_ngay: str = Field(description="YYYY-MM-DD; rỗng = hiệu lực theo điều kiện, không có ngày")
    nguyen_van: str


# Quy định chuyển tiếp (Điều 21 NĐ 238): vi phạm kết thúc trước ngày hiệu lực thì áp dụng quy định cũ
class Transition(BaseModel):
    van_ban: str = Field(examples=["Nghị định số 238/2026/NĐ-CP"])
    vi_tri: str = Field(examples=["Điều 21"])
    nguyen_van: list[str]
    hieu_luc_tu: str = Field(examples=["2026-08-15"])
    hieu_luc_nguyen_van: str


# Nguyên văn NĐ 168 trước khi bị NĐ 238 sửa
class OldText(BaseModel):
    lines: list[str]
    cau_dan: list[str] = Field(default_factory=list)
    moi: bool = Field(description="True: vị trí do NĐ 238 bổ sung mới, trước đó không có")


# Nguyên văn luật của 1 vị trí được trích (lấy thẳng từ văn bản, không qua Gemini)
class Source(BaseModel):
    vi_tri: str = Field(examples=["điểm h khoản 2 Điều 7"])
    van_ban: str = Field(examples=["Nghị định 168/2024/NĐ-CP"])
    cau_dan: list[str] = Field(default_factory=list, description="Câu dẫn khoản (mức phạt) nếu vị trí là điểm")
    noi_dung: list[str] = Field(default_factory=list)
    sua_doi: list[AmendNote] = Field(default_factory=list, description="Ghi chú sửa đổi / bổ sung / bãi bỏ")
    hieu_luc: list[EffectRule] = Field(default_factory=list, description="Hiệu lực riêng (Điều 53)")
    chuyen_tiep: Transition | None = Field(None, description="Điều 21 NĐ 238; null nếu vị trí không bị NĐ 238 sửa")
    truoc_sua_doi: OldText | None = Field(None, description="Nguyên văn trước sửa đổi; null nếu câu hỏi không nhắc thời điểm")

    # pipeline trả {} khi không có -> đổi thành null cho client dễ kiểm tra
    @field_validator("chuyen_tiep", "truoc_sua_doi", mode="before")
    @classmethod
    def empty_to_none(cls, v):
        return v or None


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
    gemini_key: bool = Field(description="Đã có GEMINI_API_KEY chưa (bước 9.3; không trả giá trị key)")


# Body lỗi Gemini của POST /ask (3.4): 429 / 502 / 503 / 504 / 500
class ErrorDetail(BaseModel):
    kind: str = Field(examples=["overloaded"], description="quota | overloaded | timeout | bad_output | config")
    message: str
