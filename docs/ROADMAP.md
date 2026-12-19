# Lộ trình project: Chatbot tra cứu luật giao thông đường bộ Việt Nam (RAG)

> File này là "sổ tay" của project. Mỗi khi xong một bước, đánh dấu `[x]` và commit.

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
Nếu đưa cả hai văn bản vào ChromaDB một cách bình thường, chatbot có thể lấy **mức phạt cũ đã bị thay thế**.

Có 3 cách xử lý :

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

## Giai đoạn 0: Chuẩn bị môi trường

- [x] 0.1 Khung thư mục, `.gitignore`, `.env.example`, `requirements.txt`, `src/config.py`
- [x] 0.2 Script `scripts/check_gemini.py` gọi thử Gemini
- [x] 0.3 Tạo venv, cài thư viện, điền key vào `.env`, chạy `python -m scripts.check_gemini` thành công
- [x] 0.4 `git init`, kiểm tra `.env` không nằm trong `git status`, push lên GitHub

**Xong khi:** Gemini trả lời được, repo đã lên GitHub và không có key.

---

## Giai đoạn 1: RAG cơ bản trên terminal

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

Sau bước 2.0 (câu dẫn khoản): câu mũ bảo hiểm → **đúng** 400.000–600.000 đ, điểm h khoản 2 Điều 7 (2/4 câu trong phạm vi đúng).

Điểm tốt: không bịa, khi thiếu dữ liệu thì Gemini nói "không có thông tin". Điểm yếu: **retrieval**, không phải LLM.
Thử thêm: đưa tay c0049 + c0050 + c0051 cho Gemini → trả lời đúng 400.000–600.000 đ, điểm h khoản 2 Điều 7.

**Xong khi:** hỏi trên terminal và nhận được câu trả lời dựa trên tài liệu.

---

## Giai đoạn 2: Chống bịa và trích dẫn

- [x] 2.0 **Câu dẫn khoản**: khi build index, gắn vào metadata của chunk bắt đầu giữa khoản (201/325 chunk) nguyên văn dòng mở đầu khoản (chứa mức phạt); pipeline chèn dòng này vào prompt. Không đổi chunk/vector → giai đoạn 6 vẫn so sánh công bằng
- [x] 2.0b **Cảnh báo index cũ**: lưu SHA-256 của file luật + code xử lý (loader/cleaner/structure/chunker/build_index) vào metadata collection; khi mở index so lại, lệch thì cảnh báo build lại; khác embedding model thì báo lỗi
- [x] 2.0c **Điều 52 sửa NĐ 100/2019**: chunk thuộc Điều có tiêu đề "Sửa đổi, bổ sung ... Nghị định số X" (9 chunk của Điều 52) được thêm dòng "Lưu ý" trong prompt: mọi Điều/khoản/điểm trong phần đó là của NĐ 100, không phải NĐ 168; system prompt thêm quy tắc 5 (ghi tên Nghị định ngay cạnh số Điều từ câu đầu; câu hỏi mơ hồ thì nói rõ không áp dụng cho Điều cùng số NĐ 168). Sửa lỗi "Điều 7 bị bãi bỏ" (thực ra là Điều 7 NĐ 100); chạy 5 lần đều đúng
- [x] 2.0d **Hiệu lực riêng (Điều 53)**: script đọc khoản 2–4 Điều 53 → 9 điểm có ngày hiệu lực riêng (01/01/2026, 01/01/2028, 01/01/2029, 1 điểm theo điều kiện); gắn vào metadata `hieu_luc` của 8 chunk (nguyên văn khoản Điều 53). Prompt: code tự so ngày với hôm nay, ghi "CHƯA có hiệu lực / đã có hiệu lực"; quy tắc 6: chưa có hiệu lực thì câu đầu phải nói. Sửa lỗi "camera khoang chở khách bị phạt 5–6 triệu" (thực tế từ 01/01/2029); chạy 3 lần đều đúng
- [x] 2.1 Metadata cho mỗi chunk: `van_ban`, `dieu`, `khoan`, `diem`, `tieu_de_dieu`, `hieu_luc`: thêm `van_ban` (tên ngắn), `khoan`, `diem` (JSON list, tính cả đoạn trích); 919/919 điểm của văn bản có trong ít nhất 1 chunk
- [x] 2.2 Prompt: chỉ dùng context, bắt buộc trích "Điểm, Khoản, Điều, văn bản", không có thì trả "Không có thông tin": câu từ chối thành hằng `NO_INFO`; `scripts/check_prompt.py` 12 câu tự chấm (từ chối đúng nguyên câu, có trích dẫn, số tiền phải có trong tài liệu, chuỗi bắt buộc từ nguyên văn luật) → **11/12**. 6/6 câu ngoài văn bản và dụ bịa đều từ chối; ô tô vượt đèn đỏ (trượt ở mốc 1.7) nay đúng. Trượt: "xe đạp dàn hàng ngang" (chunk đúng hạng 70, lỗi tìm kiếm → GĐ 6)
- [x] 2.3 Output có cấu trúc (JSON): `answer` + danh sách chunk đã dùng: Gemini trả JSON theo khuôn pydantic `LLMOutput` (`answer`, `used` = số TÀI LIỆU, `citations`); code đổi số → mã chunk; `Answer.used`, `.citations`, `.refused`, `.to_dict()`; CLI `--json` và dấu ★. Bộ test vẫn 11/12; 5/5 chunk "đã dùng" chứa đúng điểm được trích
- [x] 2.4 Ngưỡng similarity: không chunk nào đủ liên quan thì từ chối luôn, không gọi LLM: `MIN_SCORE = 0.50` chọn theo đo 34 câu (18 trong luật: thấp nhất 0,522; câu khác hẳn chủ đề 0,30–0,49 → chặn 9/16 câu ngoài luật; câu ngoài luật nhưng giống chủ đề 0,59–0,65 vẫn để prompt từ chối). `Answer.llm_skipped`. Bộ test 14 câu: 13/14, 3 câu không gọi Gemini
- [x] 2.5 Trả về đoạn luật gốc kèm câu trả lời (câu dẫn khoản + điểm): build ghi `vectorstore/law_text.json` (1311 vị trí → dòng nguyên văn + ghi chú sửa đổi); `source_texts` tra theo `citations` (bỏ vị trí của văn bản khác) → `Answer.sources` (câu dẫn khoản + dòng điểm + sửa đổi NĐ 238 + hiệu lực riêng), `not_found`. Chữ lấy thẳng từ văn bản, không qua Gemini. Bộ test 13/14, mọi trích dẫn tra được nguyên văn
- [x] 2.6 **Tự kiểm tra trích dẫn**: mọi "điểm/khoản/Điều" trong câu trả lời phải có trong các chunk đã đưa vào, không có thì cảnh báo / từ chối: `check_citations` tách mọi vị trí (cả "điểm a, điểm b khoản 2") trong answer + citations; vị trí không có trong tài liệu đã đưa → **chặn**, trả `NO_INFO` (`blocked`); citation không phải vị trí có mặt trong chunk → **cảnh báo** (`unverified`). Thử 4 câu trả lời giả (điểm bịa, Điều bịa, vị trí bịa trong chữ) đều bị bắt; bộ test 13/14, không chặn nhầm câu đúng
- [x] 2.7 Quy tắc chuyển tiếp Điều 21 NĐ 238: vi phạm trước 15/8/2026 áp dụng quy định cũ → câu trả lời ghi chú: build đọc thẳng file NĐ 238 → `vectorstore/transition.json` (nguyên văn Điều 21 + ngày hiệu lực 15/8/2026 từ khoản 1 Điều 20, bỏ đoạn trích có ngày khác). Vị trí bị NĐ 238 sửa (102/1311) → `sources[].chuyen_tiep`. Prompt chỉ kèm phần chuyển tiếp khi câu hỏi nhắc thời điểm (`TIME_RE`), quy tắc 9 có câu mẫu. Bộ test 15 câu: 14/15
- [x] 2.7b Nguyên văn trước sửa đổi: build đọc bản gốc `nd-168-2024-p1/p2.docx` (cùng loader / cleaner / structure) → `vectorstore/law_text_old.json`: 102 vị trí bị NĐ 238 đụng tới (14 vị trí mới bổ sung, bản gốc không có), verify từng dòng nằm nguyên văn trong file gốc. Câu hỏi nhắc thời điểm → prompt kèm "NGUYÊN VĂN TRƯỚC SỬA ĐỔI", quy tắc 9 lấy mức phạt từ bản gốc cho vi phạm trước 15/8/2026; CLI in "Nguyên văn trước sửa đổi". Bộ test 17 câu: 16/17
- [x] 2.8 **Unit test** (`pytest`) cho loader, cleaner, structure, chunker, câu dẫn, build_prompt (chạy nhanh, không gọi Gemini): `tests/` 44 test trong < 1 giây, dữ liệu luật giả nhỏ trong `conftest.py` + 1 test đọc file Word thật (không đổi chữ, đủ Điều 1–55); thay bảng trong `vectorstore/` bằng `monkeypatch`, không mở index, không nạp bge-m3

**Xong khi:** câu ngoài phạm vi (*"Thủ tục ly hôn?"*) bị từ chối; câu trong phạm vi có trích dẫn đúng.

---

## Giai đoạn 3: Backend FastAPI

- [x] 3.1 `schemas.py`: `AskRequest {question, top_k?}`, `AskResponse {answer, citations, sources, latency_ms}`: `src/api/schemas.py` (Pydantic): `AskRequest` (câu hỏi 3–500 ký tự, gộp khoảng trắng; `top_k` 1–10, mặc định 5), `AskResponse` (+ `refused`, `retrieved`, `llm_skipped`, `not_found`, `unverified`, `blocked`), `Source`, `Retrieved`, `Latency`, `Health`, `ErrorDetail`; 11 test trong `tests/test_api_schemas.py`
- [x] 3.2 `main.py`: `POST /ask`, `GET /health`: `src/api/main.py`, endpoint đồng bộ (FastAPI chạy trong thread), `python -X utf8 -m src.api.main` (cổng 8000). Chạy thật: mũ bảo hiểm → 200, đúng điểm h khoản 2 Điều 7; phở → từ chối không gọi Gemini (125 ms); request đầu chậm 17 s vì nạp bge-m3 lúc đó (→ 3.3); JSON khai báo `charset=utf-8` (PowerShell 5.1 đọc đúng tiếng Việt). 8 test TestClient
- [x] 3.3 Nạp embedding model + ChromaDB **một lần khi khởi động** (lifespan), không nạp lại mỗi request: `lifespan` trong `main.py` nạp bge-m3, mở Chroma, đọc 3 bảng JSON, chạy thử 1 lần embed; chưa build index → server không khởi động. Đo thật: khởi động ~20 s, request đầu tìm kiếm 134 ms (3.2: 17.427 ms). 2 test lifespan
- [x] 3.4 Xử lý lỗi: Gemini timeout / hết quota thì trả mã lỗi rõ ràng: SDK tự thử lại 4 lần (2→4→8 s) với 408/429/5xx, mỗi lần tối đa 30 s; `LLMError(kind)` → `/ask` trả 429 quota, 503 quá tải, 504 timeout, 502 JSON sai khuôn, 500 key / model sai, body `{kind, message}`, không traceback. 15 test mới (82 pass)
- [x] 3.5 Test qua Swagger UI `/docs`: 4 khuôn con có kiểu (`AmendNote`, `EffectRule`, `Transition`, `OldText`) thay `dict` → Swagger hiện đúng tên trường, không còn `additionalProp1`; `chuyen_tiep` / `truoc_sua_doi` rỗng → `null`; mô tả endpoint tiếng Việt. Thử thật: ghế trẻ em tháng 3/2026 → 200, 800.000–1.000.000 đồng kèm Điều 21 + nguyên văn trước sửa đổi; phở → từ chối 82 ms; `ab`, `top_k=50` → 422; Swagger liệt kê 200/422/429/500/502/503/504. Toàn bộ 1311 vị trí thật khớp khuôn mới. 4 test mới (86 pass)

---

## Giai đoạn 4: Giao diện Streamlit

- [x] 4.1 Ô chat, gọi API bằng `requests` (URL đọc từ biến môi trường `API_URL`): `app/streamlit_app.py`, `st.chat_input` + `st.chat_message`, lịch sử chat trong `st.session_state`; giao diện chỉ gọi HTTP, không import `src/`; mặc định `http://127.0.0.1:8000`, timeout 120 s. Chạy thật: mũ bảo hiểm → điểm h khoản 2 Điều 7; phở → từ chối, lịch sử giữ 2 lượt. Giao diện: theme xanh lam có cả chế độ sáng và tối, theo cài đặt máy (`.streamlit/config.toml`), sidebar nguồn luật + nút xóa hội thoại, câu trả lời nhiều ý thành gạch đầu dòng, số tiền in đậm, trích dẫn thành nhãn, từ chối hiện khung thông báo (`app/formatting.py`, chỉ thêm markdown, không đổi chữ). 12 test giao diện + định dạng (98 pass)
- [x] 4.2 Câu trả lời ở trên, `st.expander` chứa từng đoạn luật gốc + Điều/Khoản: mỗi vị trí trích dẫn 1 khung (lấy từ `sources` của API, không qua Gemini): câu dẫn khoản + nội dung điểm, ghi chú sửa đổi, hiệu lực riêng; câu hỏi có thời điểm thêm Điều 21 NĐ 238 + nguyên văn trước sửa đổi. Chặn markdown biến "3. Phạt tiền" thành danh sách đánh số. Chạy thật: ghế trẻ em tháng 3/2026 → 5 dòng hiển thị khớp tuyệt đối `law_text.json` / `law_text_old.json` / `transition.json`. 9 test mới (107 pass)
- [x] 4.3 Hiển thị latency, báo lỗi thân thiện khi API không chạy: dòng `⏱️ 5,1 giây · tìm kiếm 96 ms · Gemini 5006 ms` dưới mỗi câu trả lời (từ `latency_ms` của API; câu bị chặn trước Gemini ghi "không gọi Gemini"). Mọi lỗi khi gọi API → khung đỏ `st.error` có lời nhắn và cách xử lý, không còn traceback: không kết nối được (kèm lệnh chạy API), quá 120 s, 422, `kind` của API 3.4 (quota / overloaded / timeout / bad_output / config) + dòng chi tiết từ máy chủ, lỗi khác ghi mã HTTP. Lỗi lưu vào lịch sử. Ô chat giới hạn 500 ký tự. Chạy thật: API tắt → khung đỏ; API chạy → mũ bảo hiểm 5,1 giây, phở 0,1 giây không gọi Gemini. 9 test mới (116 pass)

---

## Giai đoạn 5: Bộ test và đánh giá

- [x] 5.1 `eval/testset.jsonl`: 50–100 câu `{question, expected_dieu, expected_khoan, expected_fine, in_scope}`
  - ~10–15% câu ngoài phạm vi
  - Nhiều cách diễn đạt: văn nói, viết tắt, hỏi gián tiếp
  - **Có câu hỏi về các điểm NĐ 238 sửa đổi** (để kiểm tra chatbot không trả lời theo bản cũ)
- [x] 5.2 `eval/evaluate.py` đo:
  - **Hit@k**: điều/khoản đúng có nằm trong top-k không
  - **Answer accuracy**: mức phạt khớp đáp án (regex số tiền)
  - **Citation accuracy**: trích dẫn đúng Điều/Khoản
  - **Refusal accuracy**: câu ngoài phạm vi bị từ chối đúng
- [x] 5.3 Delay + retry vì gói miễn phí Gemini giới hạn số request/phút
- [x] 5.4 Lưu kết quả baseline vào `eval/results/`

---

## Giai đoạn 6: Cải tiến và so sánh

- [x] 6.1 Chunk theo **Điều → Khoản** (regex `Điều \d+\.`, gắn tiêu đề Điều vào từng chunk). Ca cần sửa: "xe đạp dàn hàng ngang 3 xe" → c0079 hạng 70 vì chữ "xe đạp" chỉ có ở tiêu đề Điều 9, không có trong chunk
- [x] 6.2 Hybrid search: BM25 + semantic (`EnsembleRetriever` hoặc tự cài RRF)
- [x] 6.3 Reranker (ví dụ `BAAI/bge-reranker-v2-m3`)
- [x] 6.4 Điền bảng so sánh:

| Cấu hình | Hit@1 | Hit@5 | Answer acc | Citation acc | Refusal acc | Latency p50 |
|---|---|---|---|---|---|---|
| A. Chunk theo ký tự + semantic | 20.3% (14/69) | 59.4% (41/69) | 59.4% (41/69) | 58.0% (40/69) | 64.6% (51/79) | 1.4 s |
| B. Chunk theo Điều/Khoản + semantic | 26.1% (18/69) | 65.2% (45/69) | 68.1% (47/69) | 65.2% (45/69) | 72.2% (57/79) | 1.4 s |
| C. B + Hybrid (BM25 + semantic) | 30.4% (21/69) | 78.3% (54/69) | 78.3% (54/69) | 76.8% (53/69) | 83.5% (66/79) | 1.4 s |
| D. C + Reranker | 47.8% (33/69) | 82.6% (57/69) | 79.7% (55/69) | 79.7% (55/69) | 84.8% (67/79) | 14.0 s |
| E. C + Mở rộng câu hỏi (từ điển) | 46.4% (32/69) | 89.9% (62/69) | 88.4% (61/69) | 88.4% (61/69) | 89.9% (71/79) | 1.9 s |

- [x] 6.5 Sửa câu xe máy trượt tìm kiếm (vượt đèn đỏ, nồng độ cồn, cao tốc, đèn ban đêm: Điều 7 không vào top 5 → từ chối nhầm)
- [x] 6.6 Câu không nói loại xe ("đi nhậu lái xe phạt bao nhiêu?"): trả lời tách theo từng loại xe thay vì từ chối

---

## Giai đoạn 7: Logging và latency

- [x] 7.1 `logger.py`: ghi JSONL mỗi request (thời gian, câu hỏi, t_retrieve, t_llm, tổng latency, có từ chối không)
- [x] 7.2 Script tính latency p50/p95 từ log

---
 
## Giai đoạn 8: Docker

- [x] 8.1 `Dockerfile`: tải sẵn embedding model lúc build
- [x] 8.2 `docker-compose.yml`: service `api` + `ui`, chạy bằng `docker compose up`
- [x] 8.3 `.env` truyền vào lúc chạy, không nằm trong image

---

## Giai đoạn 9: Deploy Hugging Face Spaces

- [x] 9.1 Space loại **Docker** (HF **không** chạy docker-compose: 1 container, 1 cổng 7860)
- [x] 9.2 `start.sh`: uvicorn cổng 8000 (nội bộ) + Streamlit cổng 7860
- [x] 9.3 Key lưu trong **Secrets** của Space
- [x] 9.4 Quyết định: build vectorstore lúc `docker build` hay commit sẵn
- [x] 9.5 Deploy trên **Streamlit Community Cloud** `app/cloud_app.py` gọi thẳng API trong tiến trình, tự dựng index lần đầu
- [x] 9.6 Lưu sẵn vector trong repo (`data/vectors/`, khóa = hash chữ của đoạn): máy mới không phải embed lại, Streamlit Cloud không bị hạ CPU

---

## Giai đoạn 10: README chuyên nghiệp

- [ ] Bài toán, sơ đồ kiến trúc (Mermaid), tech stack
- [ ] Cách chạy: local, Docker
- [ ] Bảng kết quả giai đoạn 6
- [ ] Ảnh/GIF demo, link Space
- [ ] Hạn chế và hướng phát triển
