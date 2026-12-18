# Bước 8.1: image chạy API chatbot
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

# torch bản CPU trước (nhẹ hơn bản GPU nhiều), rồi các thư viện còn lại
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt

# Tải sẵn bge-m3 vào HF_HOME; để lớp riêng
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-m3', allow_patterns=['*.json', 'pytorch_model.bin', 'sentencepiece.bpe.model'])" \
 && HF_HUB_OFFLINE=1 python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3', device='cpu')"

# Từ đây chỉ dùng model đã tải, không gọi Hugging Face
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

COPY src/ src/
COPY app/ app/
COPY .streamlit/ .streamlit/
COPY data/raw/hop-nhat-nd-168.docx data/raw/
COPY vectorstore/ vectorstore/

EXPOSE 8000
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
