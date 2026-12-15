# Lộ trình project: Chatbot tra cứu luật giao thông đường bộ Việt Nam (RAG)

> File này là "sổ tay" của project. Mỗi khi xong một bước, đánh dấu `[x]`,
> ghi vào phần **Nhật ký** ở cuối file và commit.

## Mục tiêu

- Người dùng hỏi bằng tiếng Việt, ví dụ: *"Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"*
- Chatbot trả lời mức phạt, **trích dẫn Điều, Khoản, Điểm và văn bản** cụ thể.
- Không có thông tin trong tài liệu thì trả lời *"Không có thông tin"*, tuyệt đối không bịa.
- Hiển thị đoạn luật gốc bên dưới câu trả lời để người dùng tự kiểm tra.

## Kiến trúc

```mermaid
flowchart LR
    subgraph Indexing["Indexing (chạy 1 lần)"]
        A[PDF/DOCX văn bản luật] --> B[Làm sạch] --> C[Chunking] --> D[Embedding] --> E[(ChromaDB)]
    end
    subgraph Query["Hỏi đáp"]
        U[Người dùng] --> S[Streamlit] -->|HTTP POST /ask| F[FastAPI]
        F --> R[Retriever] --> E
        R --> G[Gemini] --> F
        F -->|answer + trích dẫn + đoạn gốc| S
    end
```

## Văn bản nguồn

Danh sách đầy đủ và link tải chính thức nằm ở [data/SOURCES.md](../data/SOURCES.md).

| Văn bản | Vai trò | Hiệu lực |
|---|---|---|
| Nghị định 168/2024/NĐ-CP | Văn bản gốc về mức phạt, trừ điểm GPLX | 01/01/2025 |
| **Nghị định 238/2026/NĐ-CP** | **Sửa đổi, bổ sung NĐ 168** (mới nhất) | **15/08/2026** |
| Luật TTATGT đường bộ 2024 | Quy tắc giao thông (mở rộng, chưa bắt buộc) | 01/01/2025 |

### ⚠️ Vấn đề quan trọng: nghị định sửa đổi
NĐ 238 **không chép lại toàn bộ** NĐ 168. Nó chỉ ghi kiểu *"Sửa đổi khoản 2 Điều 7 như sau: ..."*.
Nếu đưa cả hai văn bản vào ChromaDB một cách ngây thơ, chatbot có thể lấy **mức phạt cũ đã bị thay thế**.

Có 3 cách xử lý (bạn sẽ chọn ở bước 1.1):

| Cách | Ưu điểm | Nhược điểm |
|---|---|---|
| A. Dùng **văn bản hợp nhất** (nếu cơ quan nhà nước đã ban hành, hoặc bản "đã cập nhật" trên trang luật) | Đơn giản nhất, text đã là bản đang có hiệu lực | Phải kiểm tra kỹ nguồn; bản của trang thương mại không phải nguồn chính thức |
| B. **Tự hợp nhất bằng code**: đọc NĐ 238, tìm các câu "sửa đổi khoản X Điều Y", thay vào NĐ 168 | Hiểu sâu dữ liệu, rất đáng kể trong CV | Khó, dễ sót; NĐ sửa đổi viết không hoàn toàn đều |
| C. Đưa cả 2 văn bản vào, gắn metadata `van_ban`, `hieu_luc`, prompt dặn "ưu tiên quy định sửa đổi" | Làm nhanh | Phụ thuộc LLM, dễ trả lời sai khi retriever chỉ lấy được đoạn cũ |

---

## Cấu trúc thư mục

```
Chatbot_RAG/
├── data/
│   ├── raw/                  # PDF/DOCX gốc
│   ├── processed/            # text sạch, chunks.jsonl (gitignore)
│   └── SOURCES.md            # nguồn, link, ngày tải từng văn bản
├── docs/ROADMAP.md           # file này
├── vectorstore/              # ChromaDB (gitignore)
├── src/
│   ├── config.py
│   ├── ingest/               # loader.py, cleaner.py, chunker.py
│   ├── indexing/             # build_index.py
│   ├── rag/                  # retriever.py, prompts.py, pipeline.py
│   ├── api/                  # main.py, schemas.py
│   └── utils/                # logger.py
├── app/streamlit_app.py
├── scripts/                  # check_gemini.py, ask_cli.py
├── eval/                     # testset.jsonl, evaluate.py, results/
├── logs/                     # (gitignore)
├── Dockerfile, docker-compose.yml, start.sh
├── requirements.txt, .env.example, .gitignore
└── README.md
```

---

## Giai đoạn 0: Chuẩn bị môi trường (~0,5 ngày)

- [x] 0.1 Khung thư mục, `.gitignore`, `.env.example`, `requirements.txt`, `src/config.py`
- [x] 0.2 Script `scripts/check_gemini.py` gọi thử Gemini
- [x] 0.3 Tạo venv, cài thư viện, điền key vào `.env`, chạy `python -m scripts.check_gemini` thành công
- [x] 0.4 `git init`, kiểm tra `.env` không nằm trong `git status`, push lên GitHub

**Xong khi:** Gemini trả lời được, repo đã lên GitHub và không có key.

---

## Giai đoạn 1: RAG cơ bản trên terminal (~1 tuần)

- [x] 1.0 Chọn cách xử lý sửa đổi: **A, văn bản hợp nhất**
- [x] 1.1a Tải bản Word chính thức từ Công báo (NĐ 168 phần 1 + 2, NĐ 238), ghi vào `data/SOURCES.md`
- [x] 1.1b Ghép NĐ 168 phần 1 + 2 thành `hop-nhat-nd-168.docx`, bỏ dòng rác Công báo (`scripts/merge_nd168.py`)
- [x] 1.1c Hợp nhất NĐ 238 Điều 1–18 (sửa/bổ sung nguyên đoạn) bằng `scripts/apply_nd238.py` (đổi từ làm tay sang script)
- [x] 1.1d Áp dụng **tự động** Điều 19 (sửa cụm từ, bãi bỏ điểm) trong `scripts/apply_nd238.py`, in báo cáo từng vị trí
- [x] 1.2 `src/ingest/loader.py`: đọc DOCX hợp nhất ra danh sách khối (đoạn/bảng) đúng thứ tự, **không sửa chữ**, lưu `data/processed/01_loaded.jsonl` (bỏ so sánh pypdf/pymupdf vì PDF là bản scan, dùng Word)
- [x] 1.3 `src/ingest/cleaner.py`: bỏ 2 bảng (tiêu đề, chữ ký), NFC, NBSP/tab/xuống dòng thành dấu cách, **tách ghi chú sửa đổi ra metadata `sua_doi`**, tự kiểm chứng không đổi chữ; lưu `data/processed/02_cleaned.jsonl`
- [x] 1.4 `src/ingest/structure.py` (gắn nhãn Chương/Mục/Điều/khoản/điểm) + `src/ingest/chunker.py`: chunk theo số ký tự (1000/150, LangChain), metadata Điều/vị trí/sửa đổi, lưu `data/processed/03_chunks.jsonl`
- [x] 1.5 **Chọn embedding model**: **bge-m3** chạy CPU (`src/indexing/embedder.py`, sentence-transformers, vector 1024 chiều đã chuẩn hóa)
- [x] 1.6 **Build index**: `src/indexing/build_index.py` embed 325 chunk và lưu vào ChromaDB trên đĩa (`vectorstore/`, collection `nd168_char1000`, cosine), gọi `chromadb` trực tiếp
- [x] 1.7 `src/rag/pipeline.py` (retrieve top 5 từ Chroma → prompt có vị trí + tiêu đề Điều → Gemini, temperature 0) + `scripts/ask_cli.py` (hỏi 1 câu hoặc hỏi liên tục, in nguồn + điểm + thời gian)

**Kết quả mốc (baseline) của Giai đoạn 1**, dùng để so sánh với giai đoạn 2 và 6:

| Câu hỏi | Chunk đúng ở hạng | Trả lời | Lý do |
|---|---|---|---|
| Xe máy không đội mũ bảo hiểm | c0051 hạng 1 | "Không có thông tin" | Dòng mức phạt "2. Phạt tiền từ 400.000..." nằm ở c0049, không được lấy ra |
| Ô tô vượt đèn đỏ | c0041 hạng 11 | "Không có thông tin" | Lệch từ ngữ + chunk thiếu tiêu đề Điều |
| Xe máy uống rượu bia | Điều 7 hạng 6 | "Không có thông tin" | Top 5 toàn Điều 8, 9 (loại xe khác) |
| Xe đạp dàn hàng ngang | c0079 hạng 3 | Đúng: 100.000–200.000 đ, điểm g khoản 1 Điều 9 | Dòng mức phạt (c0078) cũng lọt top 5 |
| Thủ tục ly hôn (ngoài phạm vi) | không có | "Không có thông tin" (đúng) | |

Điểm tốt: không bịa, khi thiếu dữ liệu thì Gemini nói "không có thông tin". Điểm yếu: **retrieval**, không phải LLM.
Thử thêm: đưa tay c0049 + c0050 + c0051 cho Gemini → trả lời đúng 400.000–600.000 đ, điểm h khoản 2 Điều 7.

**Xong khi:** hỏi trên terminal và nhận được câu trả lời dựa trên tài liệu.

---

## Giai đoạn 2: Chống bịa và trích dẫn (~3–4 ngày)

- [ ] 2.1 Metadata cho mỗi chunk: `van_ban`, `dieu`, `khoan`, `diem`, `tieu_de_dieu`, `hieu_luc`
- [ ] 2.2 Prompt: chỉ dùng context, bắt buộc trích "Điểm, Khoản, Điều, văn bản", không có thì trả "Không có thông tin"
- [ ] 2.3 Output có cấu trúc (JSON): `answer` + danh sách chunk đã dùng
- [ ] 2.4 Ngưỡng similarity: không chunk nào đủ liên quan thì từ chối luôn, không gọi LLM
- [ ] 2.5 Trả về đoạn luật gốc kèm câu trả lời

**Xong khi:** câu ngoài phạm vi (*"Thủ tục ly hôn?"*) bị từ chối; câu trong phạm vi có trích dẫn đúng.

---

## Giai đoạn 3: Backend FastAPI (~2–3 ngày)

- [ ] 3.1 `schemas.py`: `AskRequest {question, top_k?}`, `AskResponse {answer, citations, sources, latency_ms}`
- [ ] 3.2 `main.py`: `POST /ask`, `GET /health`
- [ ] 3.3 Nạp embedding model + ChromaDB **một lần khi khởi động** (lifespan), không nạp lại mỗi request
- [ ] 3.4 Xử lý lỗi: Gemini timeout / hết quota thì trả mã lỗi rõ ràng
- [ ] 3.5 Test qua Swagger UI `/docs`

---

## Giai đoạn 4: Giao diện Streamlit (~2 ngày)

- [ ] 4.1 Ô chat, gọi API bằng `requests` (URL đọc từ biến môi trường `API_URL`)
- [ ] 4.2 Câu trả lời ở trên, `st.expander` chứa từng đoạn luật gốc + Điều/Khoản
- [ ] 4.3 Hiển thị latency, báo lỗi thân thiện khi API không chạy

---

## Giai đoạn 5: Bộ test và đánh giá (~1 tuần)

- [ ] 5.1 `eval/testset.jsonl`: 50–100 câu `{question, expected_dieu, expected_khoan, expected_fine, in_scope}`
  - ~10–15% câu ngoài phạm vi
  - Nhiều cách diễn đạt: văn nói, viết tắt, hỏi gián tiếp
  - **Có câu hỏi về các điểm NĐ 238 sửa đổi** (để kiểm tra chatbot không trả lời theo bản cũ)
- [ ] 5.2 `eval/evaluate.py` đo:
  - **Hit@k**: điều/khoản đúng có nằm trong top-k không
  - **Answer accuracy**: mức phạt khớp đáp án (regex số tiền)
  - **Citation accuracy**: trích dẫn đúng Điều/Khoản
  - **Refusal accuracy**: câu ngoài phạm vi bị từ chối đúng
- [ ] 5.3 Delay + retry vì gói miễn phí Gemini giới hạn số request/phút
- [ ] 5.4 Lưu kết quả baseline vào `eval/results/`

---

## Giai đoạn 6: Cải tiến và so sánh (~1 tuần)

- [ ] 6.1 Chunk theo **Điều → Khoản** (regex `Điều \d+\.`, gắn tiêu đề Điều vào từng chunk)
- [ ] 6.2 Hybrid search: BM25 + semantic (`EnsembleRetriever` hoặc tự cài RRF)
- [ ] 6.3 Reranker (ví dụ `BAAI/bge-reranker-v2-m3`)
- [ ] 6.4 Điền bảng so sánh:

| Cấu hình | Hit@5 | Answer acc | Citation acc | Refusal acc | Latency p50 |
|---|---|---|---|---|---|
| A. Chunk theo ký tự + semantic | | | | | |
| B. Chunk theo Điều/Khoản + semantic | | | | | |
| C. B + Hybrid (BM25 + semantic) | | | | | |
| D. C + Reranker | | | | | |

---

## Giai đoạn 7: Logging và latency (~1 ngày)

- [ ] 7.1 `logger.py`: ghi JSONL mỗi request (thời gian, câu hỏi, t_retrieve, t_llm, tổng latency, có từ chối không)
- [ ] 7.2 Script tính latency p50/p95 từ log

---

## Giai đoạn 8: Docker (~2–3 ngày)

- [ ] 8.1 `Dockerfile`: tải sẵn embedding model lúc build
- [ ] 8.2 `docker-compose.yml`: service `api` + `ui`, chạy bằng `docker compose up`
- [ ] 8.3 `.env` truyền vào lúc chạy, không nằm trong image

---

## Giai đoạn 9: Deploy Hugging Face Spaces (~1–2 ngày)

- [ ] 9.1 Space loại **Docker** (HF **không** chạy docker-compose: 1 container, 1 cổng 7860)
- [ ] 9.2 `start.sh`: uvicorn cổng 8000 (nội bộ) + Streamlit cổng 7860
- [ ] 9.3 Key lưu trong **Secrets** của Space
- [ ] 9.4 Quyết định: build vectorstore lúc `docker build` hay commit sẵn

---

## Giai đoạn 10: README chuyên nghiệp (~1–2 ngày)

- [ ] Bài toán, sơ đồ kiến trúc (Mermaid), tech stack
- [ ] Cách chạy: local, Docker
- [ ] Bảng kết quả giai đoạn 6
- [ ] Ảnh/GIF demo, link Space
- [ ] Hạn chế và hướng phát triển

---

## Câu ghi CV theo giai đoạn

| Giai đoạn | Câu CV (điền khi xong, kèm số liệu) |
|---|---|
| 1–2 | |
| 3–4 | |
| 5–6 | |
| 7–9 | |

## Quyết định đã chốt

| Ngày | Quyết định | Lý do |
|---|---|---|
| 2026-12-15 | Dùng NĐ 168/2024 + NĐ 238/2026 (bản sửa đổi mới nhất) | Đảm bảo mức phạt đang có hiệu lực |
| 2026-12-15 | Xử lý sửa đổi theo **cách A: văn bản hợp nhất**. Nếu chưa có bản hợp nhất chính thức thì **tự hợp nhất bằng script** (xem SOURCES.md) | Text đưa vào RAG chỉ chứa quy định đang có hiệu lực, chatbot không thể lấy nhầm mức phạt cũ |
| 2026-12-15 | Embedding: **bge-m3** chạy CPU, qua sentence-transformers | Miễn phí, không giới hạn quota (test 50–100 câu không lo lỗi 429); đọc dài 8192 token; có đầu ra sparse cho hybrid giai đoạn 6; không gửi dữ liệu ra ngoài để embed. Chấp nhận: tải ~2,3 GB, embed lần đầu ~3 phút |
| 2026-12-15 | Vector DB: gọi **`chromadb` trực tiếp** (cách A), không qua `langchain-chroma` | Thấy rõ từng bước; dùng lại `embed_documents` của bước 1.5; lấy được điểm cosine thật để đặt ngưỡng "không có thông tin" ở giai đoạn 2; ít lớp trừu tượng, dễ debug. Chấp nhận: hybrid/rerank giai đoạn 6 tự viết thêm |
| 2026-12-15 | Bước 1.4 chunk **theo số ký tự** (cách A: 1000 ký tự, overlap 150), nhưng gắn sẵn nhãn Điều/khoản/điểm cho từng khối | Làm mốc so sánh cho giai đoạn 6 (bảng trước/sau cho CV); nhãn cấu trúc dùng lại được cho chunk theo Điều và cho trích dẫn ở giai đoạn 2 |
| 2026-12-15 | Ghi chú nguồn sửa đổi: **tách ra metadata** `sua_doi` (cách B), không để trong text | Đoạn luật hiển thị dưới câu trả lời phải đúng câu chữ luật; ghi chú trong text gây nhiễu embedding (ví dụ "khoản 6 Điều 19" khớp nhầm); vẫn trích dẫn được "sửa đổi bởi NĐ 238/2026" từ metadata |
| 2026-12-15 | Đổi Điều 1–18 từ làm tay sang **script** (`apply_nd238.py`): 41 thao tác khai báo trong danh sách `OPS`, nội dung lấy thẳng từ file NĐ 238 | Không gõ lại nên không sai chính tả; mỗi thao tác tự kiểm tra nhãn/vị trí; làm lại được từ đầu bằng 2 lệnh |
| 2026-12-15 | ~~Hợp nhất NĐ 238 theo cách thủ công + script~~ → **Chỉ dùng script** cho mọi bước xử lý văn bản luật (ghép, áp dụng sửa đổi, kiểm toán). Word **chỉ để đọc, đối chiếu**, không sửa trực tiếp `hop-nhat-nd-168.docx`. Phát hiện sai thì sửa trong script rồi chạy lại 3 lệnh | Trộn tay + script thì khi có lỗi không biết lỗi từ đâu. Script: làm lại được, mọi thay đổi có trong code, `audit_nd238.py` bắt được cả chỗ vá tay |

## Nhật ký

- **2026-12-15**: Xong 0.1, 0.2 (khung project, config, script gọi thử Gemini).
- **2026-12-15**: Chọn cách A (văn bản hợp nhất). Tra cứu chưa thấy VBHN chính thức NĐ 168 + NĐ 238.
- **2026-12-15**: Xong 0.3. Gọi Gemini thành công. `gemini-2.5-flash` báo 404 (không còn cấp cho người dùng mới), đổi sang `gemini-3.5-flash-lite`.
- **2026-12-15**: Bước 1.1: PDF trên vanban.chinhphu.vn là bản scan. Tải bản Word từ Công báo (NĐ 168 gồm 2 phần: Điều 1–39 và 40–55; NĐ 238 có 21 Điều, 61 chỉ dẫn sửa đổi). Lỗi gặp: đổi đuôi .doc thành .docx không đổi định dạng, phải Save As.
- **2026-12-15**: Xong 1.1b bằng `scripts/merge_nd168.py`. Chỗ cắt giữa 2 số Công báo nằm **giữa Điều 39** (phần 2 bắt đầu từ khoản 3). Kết quả: 1362 đoạn, đủ Điều 1–55, Điều 39 đủ khoản 1–10, 0 dòng rác.
- **2026-12-15**: Xong 1.7, **hoàn thành Giai đoạn 1**. Pipeline: embed câu hỏi → top 5 Chroma → prompt đánh số TÀI LIỆU [1..5], mỗi tài liệu ghi văn bản, vị trí, tiêu đề Điều, ghi chú sửa đổi NĐ 238 → Gemini (`gemini-3.5-flash-lite`, temperature 0, system instruction: chỉ dùng tài liệu, không có thì nói "Không có thông tin", ghi điểm/khoản/Điều). Thời gian: tìm kiếm ~100 ms, Gemini 0,7–2,7 s, prompt ~6.000 ký tự. Kết quả mốc ở bảng trên: 1/4 câu trong phạm vi trả lời đúng, 3/4 từ chối, 0 câu bịa; câu ngoài phạm vi bị từ chối. **Phát hiện:** câu mũ bảo hiểm có chunk hành vi hạng 1 nhưng vẫn từ chối vì dòng mức phạt ở chunk khác (c0049, không phải c0050 như ghi ở 1.4 — đã sửa); đưa đủ 3 chunk thì trả lời đúng → lỗi nằm ở cách cắt chunk / retrieval. Ưu tiên cho giai đoạn 2 & 6: mỗi chunk phải mang theo dòng mức phạt của khoản và tiêu đề Điều.
- **2026-12-15**: Xong 1.6. `build_index.py` chạy lại pipeline trong bộ nhớ, kiểm tra chunk, embed (198 s) rồi ghi 325 chunk vào ChromaDB (`vectorstore/`, 6,4 MB, không lên git). Metadata dạng list/dict lưu thành chuỗi JSON vì Chroma chỉ nhận str/int/float/bool. Mỗi lần build xóa collection cũ, tạo lại sạch. Kiểm tra khi mở lại từ đĩa: đủ 325 id, text giống từng ký tự, vector giống vector vừa embed, metadata đọc lại khớp, top 5 tìm qua Chroma (HNSW, tìm gần đúng) trùng tính tay. Mở index ~1,7 s. Câu mẫu "mũ bảo hiểm" → c0051 điểm 0,724, khớp bước 1.5.
- **2026-12-15**: Xong 1.5. bge-m3 trên CPU (Ryzen AI 7 350, không có GPU NVIDIA; Radeon không dùng được cho PyTorch trên Windows): nạp model 10s, embed 325 chunk 166s (~0,5 s/chunk, chỉ làm 1 lần), mỗi câu hỏi ~100 ms. Token/chunk 48–354, không chunk nào vượt 512 (không bị cắt cụt). Thử 5 câu: "mũ bảo hiểm" → đúng Điều 7 hạng 1; "xe đạp dàn hàng ngang" → Điều 9 hạng 1. **Phát hiện quan trọng:** "ô tô vượt đèn đỏ" → chunk đúng (khoản 9 Điều 6) chỉ hạng 11; "xe máy uống rượu bia" → hạng 1–2 lại là Điều 9 (xe đạp), Điều 7 (xe máy) hạng 6. Nguyên nhân: **loại xe chỉ nằm ở tiêu đề Điều** ("Xử phạt người điều khiển xe mô tô..."), chunk cắt giữa Điều không chứa tiêu đề → model không phân biệt ô tô / xe máy / xe đạp. Câu ngoài phạm vi (ly hôn) điểm cao nhất 0,50 so với 0,60–0,72 câu trong phạm vi: có khoảng cách nhưng hẹp. → Ghi cho giai đoạn 6: thêm tiêu đề Điều vào đầu mỗi chunk.
- **2026-12-15**: Xong 1.4 (cách A: theo ký tự, làm mốc cho giai đoạn 6). 325 chunk, dài 201–999 ký tự (trung bình 846); 49 chunk chứa > 1 Điều; 80 chunk có nguồn sửa đổi NĐ 238. Gắn nhãn: 55 Điều, khoản liên tục, 15 khối trích dẫn (đều ở Điều 52, theo dõi ngoặc kép nhiều dòng). Kiểm tra: mọi ký tự nằm trong ít nhất 1 chunk, không chunk nào > 1000, chunk không bị đổi chữ (đã thử cố ý làm sai 3 kiểu, đều bắt được). **Nhược điểm ghi nhận để so sánh giai đoạn 6:** câu mẫu "không đội mũ bảo hiểm" (điểm h khoản 2 Điều 7) nằm ở chunk c0051 nhưng mức phạt "2. Phạt tiền từ..." lại ở chunk c0049 (cách 2 chunk; ghi nhầm c0050, đã sửa ở bước 1.7); overlap 150 không cứu được vì dòng trước dài hơn 150 ký tự.
- **2026-12-15**: Xong 1.3. 1379 khối vào, 1377 ra (bỏ 2 bảng). 8 khối đổi sang NFC, 156 khối có NBSP/tab/xuống dòng, tách 103 ghi chú từ 102 khối (bỏ trùng còn 102). Kiểm chứng: 0 khối đổi chữ, 0 ghi chú sót, 0 khối rỗng; đã thử cố ý đổi số tiền / bỏ dấu ";" / bỏ ghi chú thì kiểm chứng đều bắt được. Điểm bị bãi bỏ còn text `d)` + `sua_doi.loai = "bai_bo"`, chunker (1.4) sẽ dựa vào metadata để hiển thị "(đã bãi bỏ)".
- **2026-12-15**: Xong 1.2. Loader đọc 1379 khối (1377 đoạn + 2 bảng: tiêu đề và chữ ký), 266.920 ký tự, 55 Điều; 153 khối có NBSP để bước 1.3 xử lý. Đối chiếu với python-docx: 0/1377 đoạn khác chữ. Lỗi gặp: đọc nhầm `<w:tab>` trong `<w:pPr>` (khai báo điểm dừng tab) thành ký tự tab, sửa bằng cách chỉ đọc trong run `<w:r>`. Cũng sửa `merge_nd168`/`apply_nd238` lưu docx **ổn định từng byte** (giờ cố định trong zip) để chạy lại không làm git báo file đổi.
- **2026-12-15**: Xong 1.1d, **hoàn thành bước 1.1** (file hợp nhất NĐ 168 + NĐ 238 đầy đủ). Điều 19: 17 chỉ dẫn sửa cụm từ tại 52 vị trí + bãi bỏ 4 điểm (khoản 17 Điều 32), tổng 57 đoạn. File cuối: 1377 đoạn, 102 đoạn có ghi chú nguồn NĐ 238, cấu trúc đạt. Bẫy đã xử lý: so khớp không phân biệt hoa thường ("Trung ương"), khoảng trắng linh hoạt (NBSP, 2 dấu cách), tách ghi chú nguồn trước khi tìm cụm từ. **Nguyên tắc: không thêm / xóa / sửa câu chữ luật ngoài đúng chỉ dẫn của NĐ 238**. Không tự dọn dấu câu, kể cả khi bỏ cụm từ làm câu đọc hơi lạ (ví dụ "biển số xe; theo quy định" ở điểm b khoản 7 Điều 32 giữ đúng như NĐ 238 để lại). Kiểm toán bằng `scripts/audit_nd238.py`: so từng đoạn với bản gốc, 1229 không đổi, 92 nguyên văn NĐ 238, 52 sửa cụm từ, 4 bãi bỏ, 77 đoạn bị thay; **0 thay đổi không có căn cứ**. Lưu ý cho giai đoạn 2: Điều 21 NĐ 238 (chuyển tiếp) — vi phạm xảy ra **trước 15/8/2026** áp dụng quy định cũ.
- **2026-12-15**: Xong 1.1c. `apply_nd238.py` áp dụng 41/41 thao tác (thay điểm/khoản, chèn khoản 1a, 3a, 8a, 9a, điểm n, k1..., thay nguyên Điều 42, 43, 44, sửa đoạn thứ hai điểm a khoản 3 Điều 50). 46 đoạn có ghi chú nguồn NĐ 238; 1377 đoạn; cấu trúc đạt. Có chặn chạy 2 lần.
- **2026-12-15**: Kiểm tra file hợp nhất, phát hiện khoản 1 Điều 46 dùng **đánh số tự động** của Word (số "1." không có trong text). Script thêm `fix_auto_numbering`, và `verify` kiểm tra thêm: không còn số tự động, khoản liên tục. Ghi chú cho các bước sau: Điều 52 chứa **đoạn trích sửa NĐ 100** (mở đầu `“`), chunker phải bỏ qua khi đọc số khoản/điểm; 11 từ không ở dạng Unicode NFC và 360 ký tự NBSP sẽ xử lý ở bước 1.3 (làm sạch).
- **2026-12-15**: Xong 0.4, **hoàn thành Giai đoạn 0**. Push lên `github.com/LeQuocDung64/Chatbot_RAG` (nhánh `main`), đã kiểm tra không có `.env`. Ghi sổ tay lệnh vào `docs/COMMANDS.md`.
