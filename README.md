---
title: Tra cứu mức phạt giao thông
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
short_description: Chatbot RAG tra cứu mức phạt giao thông (NĐ 168/2024)
---

# Tra cứu mức phạt giao thông

Chatbot RAG trả lời câu hỏi về mức phạt vi phạm giao thông đường bộ theo Nghị định 168/2024/NĐ-CP
(đã hợp nhất sửa đổi của Nghị định 238/2026/NĐ-CP), có trích dẫn điểm / khoản / Điều và nguyên văn điều luật.

**Link deploy:** [![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://tracuumucphat.streamlit.app)

(Web ngủ sau 12 giờ không có truy cập, lần mở đầu chờ vài phút)

![Giao diện: câu trả lời có trích dẫn và khung nguyên văn điều luật](assets/demo.png)

## Bài toán

Tra mức phạt giao thông trong văn bản luật rất mất thời gian: Nghị định 168/2024 có 55 Điều, mỗi Điều nhiều khoản,
mỗi khoản nhiều điểm, lại bị Nghị định 238/2026 sửa đổi một phần. Chatbot thông thường dễ trả lời sai mức tiền
hoặc bịa điều luật. Dự án này đặt 4 yêu cầu:

| Yêu cầu | Cách đáp ứng |
|---|---|
| Trích dẫn chính xác điểm / khoản / Điều / văn bản | Mỗi chunk gắn metadata vị trí; câu trả lời nhắc vị trí không có trong các đoạn đã tìm thì bị chặn, chuyển thành từ chối |
| Không có trong văn bản thì nói "không có thông tin" | Điểm tìm kiếm dưới ngưỡng thì từ chối, không gọi Gemini; prompt cấm dùng kiến thức ngoài |
| Không bịa | Gemini chỉ thấy các đoạn luật tìm được, temperature 0, trả JSON theo khuôn |
| Hiện nguyên văn điều luật | Nguyên văn lấy thẳng từ văn bản đã xử lý (không qua LLM), hiển thị trong khung "Xem nguyên văn" |

## Kiến trúc

```mermaid
flowchart TB
    subgraph IDX["Dựng index (chạy 1 lần)"]
        D["File Word<br/>NĐ 168 hợp nhất NĐ 238"] --> L["Đọc + làm sạch<br/>python-docx"]
        L --> S["Gắn nhãn Điều / khoản / điểm"]
        S --> C["Cắt chunk theo khoản<br/>473 chunk"]
        C --> E["Embed bge-m3<br/>dùng lại vector lưu sẵn"]
        E --> V[("ChromaDB")]
        C --> J[("Nguyên văn JSON")]
    end
    subgraph ASK["Trả lời câu hỏi"]
        Q["Câu hỏi"] --> X["Mở rộng từ đồng nghĩa<br/>vd: nhậu → nồng độ cồn"]
        X --> H["Tìm hybrid<br/>BM25 + cosine, gộp RRF"]
        V --> H
        H --> T{"Điểm ≥ 0,50?"}
        T -- "không" --> R["Từ chối:<br/>không có thông tin"]
        T -- "có" --> G["Gemini<br/>JSON + trích dẫn"]
        G --> K{"Trích dẫn có trong<br/>chunk đã tìm?"}
        K -- "không" --> R
        K -- "có" --> A["Câu trả lời<br/>+ nguyên văn điều luật"]
        J --> A
    end
    A --> API["FastAPI /ask"] --> UI["Streamlit"]
```

- **Chunk theo khoản:** luật xử phạt viết kiểu "câu dẫn khoản (mức tiền) + danh sách điểm (hành vi)", nên mỗi chunk
  là 1 khoản kèm câu dẫn, để mức tiền và hành vi luôn nằm cùng nhau.
- **Tìm hybrid:** BM25 bắt đúng từ khóa luật ("nồng độ cồn", "mũ bảo hiểm"), cosine bắt câu hỏi đời thường;
  gộp 2 bảng xếp hạng bằng Reciprocal Rank Fusion.
- **Hai lớp chống bịa:** ngưỡng điểm trước khi gọi LLM, và kiểm tra trích dẫn sau khi LLM trả lời.

## Tech stack

| Thành phần | Công nghệ |
|---|---|
| Ngôn ngữ | Python 3.13 |
| Đọc văn bản | python-docx |
| Cắt chunk | LangChain text splitters + bộ cắt theo khoản tự viết |
| Embedding | BAAI/bge-m3 (sentence-transformers, chạy CPU) |
| Vector database | ChromaDB |
| Tìm từ khóa | BM25 tự cài đặt, gộp với vector bằng RRF |
| LLM | Google Gemini (`gemini-3.5-flash-lite`, temperature 0, JSON schema bằng Pydantic) |
| API | FastAPI + Uvicorn |
| Giao diện | Streamlit |
| Kiểm thử | pytest (283 test), bộ đánh giá 79 câu hỏi |
| Đóng gói | Docker, Docker Compose |
| Deploy | Streamlit Community Cloud |

## Cách chạy

Cần: Python 3.13, khoảng 4 GB RAM trống, key Gemini lấy tại [Google AI Studio](https://aistudio.google.com/apikey).

### Chạy trên máy (Windows PowerShell)

```powershell
git clone https://github.com/LeQuocDung64/Chatbot_RAG.git
cd Chatbot_RAG
python -m venv .venv
.venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cpu   # bản CPU, nhẹ hơn bản GPU 
pip install -r requirements.txt
copy .env.example .env                                               # mở .env, điền GEMINI_API_KEY
python -X utf8 -m src.indexing.build_index                           # dựng index
```

Sau đó chọn 1 trong 3 cách:

| Cách | Lệnh | Mở |
|---|---|---|
| Giao diện (1 tiến trình) | `streamlit run app/cloud_app.py` | http://localhost:8501 |
| API + giao diện riêng | `python -X utf8 -m src.api.main`, rồi ở cửa sổ khác `streamlit run app/streamlit_app.py` | http://localhost:8501, Swagger http://127.0.0.1:8000/docs |
| Dòng lệnh | `python -X utf8 -m scripts.ask_cli "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"` | |

Lần đầu chạy sẽ tải model bge-m3 (khoảng 2,3 GB).

### Chạy bằng Docker

```powershell
copy .env.example .env     # điền GEMINI_API_KEY
docker compose up --build
```

Giao diện: http://localhost:8501 · API: http://localhost:8000/docs. Image khoảng 7 GB (đã gồm model và index),
lần build đầu mất 10–15 phút. Key chỉ truyền vào lúc chạy qua `env_file`, không nằm trong image.

### Kiểm thử và đánh giá

```powershell
python -X utf8 -m pytest                               # 283 test, không gọi Gemini
python -X utf8 -m eval.evaluate --retrieval-only       # chỉ đo tìm kiếm, không tốn quota
python -X utf8 -m eval.evaluate --save ten_lan_chay    # chấm đủ 79 câu (gọi Gemini)
python -X utf8 -m eval.latency                         # latency p50 / p95 từ log request
```

## Kết quả đánh giá

Bộ test tự xây 79 câu: 69 câu trong phạm vi (có đáp án Điều / khoản / điểm và mức phạt), 10 câu ngoài phạm vi (phải từ chối).

| Thước đo | Cách chấm |
|---|---|
| Hit@k | Vị trí luật đúng nằm trong top k đoạn tìm được |
| Answer acc | Câu trả lời có đủ mức phạt thấp và cao (hoặc "cảnh cáo") |
| Citation acc | Có trích dẫn trùng vị trí đúng |
| Refusal acc | Câu ngoài phạm vi thì từ chối, câu trong phạm vi thì không (tính trên 79 câu) |

Mỗi dòng thêm 1 cải tiến so với dòng trước:

| Cấu hình | Hit@1 | Hit@5 | Answer acc | Citation acc | Refusal acc | Latency p50 |
|---|---|---|---|---|---|---|
| A. Chunk theo ký tự + semantic | 20.3% | 59.4% | 59.4% | 58.0% | 64.6% | 1.4 s |
| B. Chunk theo Điều / khoản + semantic | 26.1% | 65.2% | 68.1% | 65.2% | 72.2% | 1.4 s |
| C. B + Hybrid (BM25 + semantic) | 30.4% | 78.3% | 78.3% | 76.8% | 83.5% | 1.4 s |
| D. C + Reranker (bge-reranker-v2-m3) | 47.8% | 82.6% | 79.7% | 79.7% | 84.8% | 14.0 s |
| E. C + Mở rộng câu hỏi (từ điển) | 46.4% | 89.9% | 88.4% | 88.4% | 89.9% | 1.9 s |
| **E + trả lời theo loại xe (đang dùng)** | **46.4%** | **89.9%** | **89.9%** | **89.9%** | **91.1%** | **1.9 s** |

Nhận xét:
- Chunk theo khoản và tìm hybrid là 2 bước tăng mạnh nhất (Hit@5 từ 59% lên 78%).
- Reranker tăng Hit@1 nhưng chậm gấp 10 lần trên CPU (14 s), nên **tắt**. Mở rộng câu hỏi bằng từ điển
  ("nhậu" → "nồng độ cồn", "xe máy" → "xe mô tô, xe gắn máy") cho kết quả tốt hơn mà chỉ thêm 0,5 s.
- Câu hỏi không nói loại xe được trả lời tách theo từng loại xe, kèm lời nhắc nói rõ loại xe, thay vì từ chối.

## Hạn chế và hướng phát triển

**Hạn chế đã biết**
- Câu hỏi gõ không dấu ("xe may khong doi mu") tìm kém hơn nhiều.
- Hit@1 mới 46%: đoạn đúng thường nằm trong top 5 nhưng chưa đứng đầu; khoảng 10% câu vẫn trả lời sai hoặc từ chối nhầm.
- Một số hành vi ít gặp (xe đạp, người đi bộ) và từ viết tắt ("GPLX") chưa có trong từ điển mở rộng, dễ bị từ chối nhầm.
- Chỉ có Nghị định 168/2024 (hợp nhất NĐ 238/2026), chưa có các văn bản liên quan khác.
- Bản demo dùng Gemini gói miễn phí (giới hạn lượt gọi mỗi phút / mỗi ngày) và Streamlit Cloud miễn phí (app ngủ, CPU yếu).

**Hướng phát triển**
- Xử lý câu hỏi không dấu (khôi phục dấu trước khi tìm); mở rộng từ điển từ log câu hỏi thật.
- Thử reranker nhẹ hơn để tăng Hit@1 mà vẫn dưới 3 giây.
- Thêm các văn bản liên quan, cập nhật khi có nghị định sửa đổi mới.
- Ghi lại câu hỏi bị từ chối để bổ sung bộ test và từ điển.

> Thông tin chỉ để tham khảo, không thay thế tư vấn pháp lý.
