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

# Bước 9.1: HF Spaces chạy container bằng user ID 1000; từ đây file trong /app thuộc user này (Chroma, log cần ghi)
RUN useradd -m -u 1000 user && chown user:user /app
USER user

# Tải sẵn bge-m3 vào HF_HOME; để lớp riêng
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-m3', allow_patterns=['*.json', 'pytorch_model.bin', 'sentencepiece.bpe.model'])" \
 && HF_HUB_OFFLINE=1 python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3', device='cpu')"

# Từ đây chỉ dùng model đã tải, không gọi Hugging Face
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

# Bước 9.4: dựng index từ file luật Word ngay lúc build (repo không có vectorstore/); chỉ copy phần build_index cần
# nên sửa code API / giao diện không phải embed lại
COPY --chown=user src/__init__.py src/
COPY --chown=user src/config.py src/
COPY --chown=user src/ingest/ src/ingest/
COPY --chown=user src/indexing/ src/indexing/
COPY --chown=user data/raw/ data/raw/
COPY --chown=user data/vectors/ data/vectors/
RUN python -m src.indexing.build_index

COPY --chown=user src/ src/
COPY --chown=user app/ app/
COPY --chown=user .streamlit/ .streamlit/
COPY --chown=user start.sh .

# Bước 9.2: mặc định chạy như trên HF Spaces (API nội bộ + giao diện cổng 7860); compose ghi đè lệnh cho từng service
EXPOSE 7860
CMD ["bash", "start.sh"]
