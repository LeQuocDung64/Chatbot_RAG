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
→ **Tự hợp nhất thủ công** theo quy trình dưới.

### Quy trình tự hợp nhất thủ công
1. Mở `nd-168-2024-p1.docx`, copy toàn bộ phần 2 (`p2`) dán nối vào cuối, lưu thành `hop-nhat-nd-168.docx`.
2. Đọc NĐ 238 từng mục "sửa đổi / bổ sung / bãi bỏ ... Điều X".
3. Thay đổi tương ứng trong file hợp nhất:
   - **sửa đổi**: thay đoạn cũ bằng đoạn mới;
   - **bổ sung**: chèn vào đúng vị trí (ví dụ khoản 8a nằm sau khoản 8);
   - **bãi bỏ**: xóa đoạn, ghi "(đã bãi bỏ)".
4. Ghi mỗi thay đổi vào bảng nhật ký dưới đây, để sau này kiểm tra lại và viết test giai đoạn 5.

| Điều/Khoản trong NĐ 168 | Loại thay đổi | Căn cứ (điều/khoản trong NĐ 238) | Đã kiểm tra |
|---|---|---|---|
| | | | |

## Checklist kiểm tra file

- [x] PDF ký số trên vanban.chinhphu.vn có lớp chữ không? → **Không** (bản scan)
- [x] File Word từ Công báo: mở được, là `.docx` thật (magic bytes `50 4B 03 04`)
- [x] NĐ 168 đủ 2 phần: p1 = Điều 1–39, p2 = Điều 40–55, liên tục, không thiếu Điều nào
- [ ] Ghép p1 + p2 thành 1 file, bỏ dòng rác của Công báo ("(Xem tiếp Công báo số 77 + 78)", "(Tiếp theo Công báo số 75 + 76)", tiêu đề "VĂN BẢN QUY PHẠM PHÁP LUẬT")
- [ ] Hợp nhất NĐ 238: xem checklist [docs/ND238_CHECKLIST.md](../docs/ND238_CHECKLIST.md) (61 chỉ dẫn)
- [ ] Có văn bản nào **mới hơn** NĐ 238 sửa đổi NĐ 168 không?
