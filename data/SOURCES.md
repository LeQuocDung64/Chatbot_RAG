# Nguồn văn bản luật

> Chỉ dùng **nguồn chính thức của Chính phủ**. Trang thương mại (thuvienphapluat, luatvietnam...)
> chỉ dùng để đọc tham khảo / đối chiếu. Mỗi file tải về, ghi lại ngày tải vào bảng dưới.

## File dùng cho RAG: bản Word từ Công báo

| # | Văn bản | Hiệu lực | Nguồn (Công báo) | Tên file trong `data/raw/` | Ngày tải |
|---|---|---|---|---|---|
| 1a | NĐ 168/2024/NĐ-CP, **phần 1** (Công báo số 75 + 76) | 01/01/2025 | [Trang Công báo NĐ 168](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-168-2024-nd-cp-43733.htm) → Tải về → file `.doc` số 75+76 | `nd-168-2024-p1.doc` | |
| 1b | NĐ 168/2024/NĐ-CP, **phần 2** (Công báo số 77 + 78) | | như trên → file `.doc` số 77+78 | `nd-168-2024-p2.doc` | |
| 2 | NĐ 238/2026/NĐ-CP: sửa đổi, bổ sung một số điều của NĐ 168 (ban hành 26/06/2026) | 15/08/2026 | [Trang Công báo NĐ 238](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-238-2026-nd-cp-469913/66580.htm) → Tải về → file `.docx` | `nd-238-2026.docx` | |
| 3 | **Văn bản hợp nhất NĐ 168 + NĐ 238** (file chính đưa vào RAG) | 15/08/2026 | Tự hợp nhất từ 1a + 1b + 2 | `hop-nhat-nd-168.docx` | |

NĐ 168 dài (khoảng 95 trang Công báo) nên Công báo đăng thành **2 số liên tiếp**. Phải tải **cả 2 phần** rồi ghép lại.
File `.doc` (Word cũ): mở bằng Word → **File → Save As → Word Document (.docx)**. Thư viện Python `python-docx` chỉ đọc được `.docx`.

## File đối chiếu: bản scan có chữ ký số (không dùng cho RAG)

| Văn bản | Nguồn | Tên file |
|---|---|---|
| NĐ 168/2024 | [vanban.chinhphu.vn](https://vanban.chinhphu.vn/?pageid=27160&docid=212167) · [PDF](https://datafiles.chinhphu.vn/cpp/files/vbpq/2025/01/168-nd-cp.signed.pdf) | `nd-168-2024.pdf` |
| NĐ 238/2026 | [vanban.chinhphu.vn](https://vanban.chinhphu.vn/?pageid=27160&docid=218613) · [PDF](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/7/238-ndcp.signed.pdf) | `nd-238-2026.pdf` |

Kiểm tra ngày 15/12/2026 bằng PyMuPDF: 2 file PDF này là **bản scan**, mỗi trang là 1 ảnh, không có lớp chữ
(NĐ 168: 111 trang, NĐ 238: 14 trang; chỉ trích được ~149 ký tự, là dòng thông tin chữ ký số).
Giữ lại để **đối chiếu khi nghi ngờ** bản Word có sai sót.

## Cách tìm văn bản trên nguồn chính thức

- **Công báo** (có bản Word): [congbao.chinhphu.vn](https://congbao.chinhphu.vn) → ô "Tìm kiếm văn bản" → gõ số ký hiệu (ví dụ `168/2024/NĐ-CP`) → mở văn bản → **Tải về**.
- **Hệ thống văn bản Chính phủ** (thường chỉ có PDF ký số): [vanban.chinhphu.vn → Tìm kiếm văn bản](https://vanban.chinhphu.vn/?pageid=41852&mode=0) → chọn năm → gõ số ký hiệu.
- Ô tìm kiếm trên đầu trang **chinhphu.vn** là tìm **tin tức**, không tìm văn bản.

## Đã chọn: cách A, văn bản hợp nhất

Chỉ file số 3 được đưa vào pipeline RAG.

Tra cứu ngày 15/12/2026: **chưa có văn bản hợp nhất (VBHN) chính thức** của NĐ 168 + NĐ 238
(đã tìm trên Công báo; Công báo có mục "Văn bản hợp nhất" nhưng chưa có VBHN cho NĐ 168).
→ **Tự hợp nhất, chỉ bằng script** (không sửa tay).

### Trạng thái (15/12/2026)
- Ghép p1 + p2: `scripts/merge_nd168.py` ✅
- NĐ 238 Điều 1–18: `scripts/apply_nd238.py` ✅ (41 thao tác, 46 ghi chú nguồn)
- NĐ 238 Điều 19 (sửa cụm từ + bãi bỏ điểm): `scripts/apply_nd238.py` ✅ (57 đoạn)
- **File hợp nhất hoàn chỉnh**: `hop-nhat-nd-168.docx`: 1377 đoạn, 102 đoạn có ghi chú nguồn NĐ 238
- Không đưa vào file hợp nhất: Điều 20 (hiệu lực 15/8/2026) và Điều 21 (chuyển tiếp) của NĐ 238. Ghi nhớ cho chatbot: vi phạm **xảy ra và kết thúc trước 15/8/2026** thì áp dụng quy định cũ.

**Nguyên tắc:** file hợp nhất chỉ được khác văn bản gốc ở đúng những chỗ NĐ 238 chỉ dẫn. Không thêm, xóa, sửa câu chữ luật theo ý mình, kể cả dấu câu. Chỉ được thêm ghi chú nguồn "(Được ... Nghị định số 238/2026/NĐ-CP)".

**Tạo lại file hợp nhất từ đầu và kiểm toán (3 lệnh):**
```powershell
python -m scripts.merge_nd168 --force
python -m scripts.apply_nd238
python -m scripts.audit_nd238
```
Lệnh cuối phải in "KIỂM TOÁN ĐẠT". Nếu báo "KHÔNG CÓ CĂN CỨ" thì file có chỗ sửa sai, không được dùng.

### Quy tắc: chỉ dùng script
- **Không sửa tay** `hop-nhat-nd-168.docx`. Mở bằng Word chỉ để đọc, đối chiếu. Nếu lỡ lưu trong Word thì chạy lại 3 lệnh trên.
- Phát hiện sai → sửa trong script (`OPS`, `PHRASE_OPS`, `REPEALS` trong `apply_nd238.py`) → chạy lại 3 lệnh.
- Có nghị định mới sửa đổi NĐ 168 → viết script `apply_<số>.py` theo cùng cách, thêm vào chuỗi lệnh, mở rộng kiểm toán.
- Nhật ký thay đổi chính là danh sách thao tác trong script, kèm báo cáo khi chạy, không ghi tay.

## Checklist kiểm tra file

- [x] PDF ký số trên vanban.chinhphu.vn có lớp chữ không? → **Không** (bản scan)
- [x] File Word từ Công báo: mở được, là `.docx` thật (magic bytes `50 4B 03 04`)
- [x] NĐ 168 đủ 2 phần: p1 = Điều 1–39, p2 = Điều 40–55, liên tục, không thiếu Điều nào
- [x] Ghép p1 + p2 thành `hop-nhat-nd-168.docx`, bỏ dòng rác của Công báo: `python -m scripts.merge_nd168` (đã chạy, kiểm tra đạt)
- [x] Hợp nhất NĐ 238 (`apply_nd238`, kiểm toán `audit_nd238` đạt): xem checklist [docs/ND238_CHECKLIST.md](../docs/ND238_CHECKLIST.md) (61 chỉ dẫn)
- [ ] Có văn bản nào **mới hơn** NĐ 238 sửa đổi NĐ 168 không?
