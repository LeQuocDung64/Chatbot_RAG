# Nguồn văn bản luật

> Ưu tiên tải từ **nguồn chính thức của Chính phủ**. Trang thương mại (thuvienphapluat, luatvietnam...)
> chỉ dùng để đọc tham khảo / đối chiếu. Mỗi file tải về, ghi lại ngày tải vào bảng dưới.

| # | Văn bản | Hiệu lực | Nguồn chính thức | Tên file trong `data/raw/` | Ngày tải |
|---|---|---|---|---|---|
| 1 | Nghị định 168/2024/NĐ-CP: xử phạt VPHC về TTATGT đường bộ; trừ điểm, phục hồi điểm GPLX | 01/01/2025 | vanban.chinhphu.vn / congbao.chinhphu.vn (tìm "168/2024/NĐ-CP") | `nd-168-2024.pdf` | |
| 2 | Nghị định 238/2026/NĐ-CP: sửa đổi, bổ sung một số điều của NĐ 168/2024 (ban hành 26/06/2026) | 15/08/2026 | [Công báo](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-238-2026-nd-cp-469913/66580.htm) · [vanban.chinhphu.vn](https://vanban.chinhphu.vn/?amp=&docid=218613&pageid=27160) | `nd-238-2026.pdf` | |
| 3 | **Văn bản hợp nhất NĐ 168 + NĐ 238** (file chính đưa vào RAG) | 15/08/2026 | Xem thứ tự tìm bên dưới | `hop-nhat-nd-168.docx` | |

## Đã chọn: cách A, văn bản hợp nhất

Chỉ file số 3 được đưa vào pipeline RAG. File 1 và 2 giữ lại để đối chiếu.

Tra cứu ngày 15/12/2026: **chưa thấy văn bản hợp nhất (VBHN) chính thức** của NĐ 168 + NĐ 238.

### Thứ tự tìm bản hợp nhất
1. VBHN chính thức của Bộ Công an (cơ quan chủ trì), trên vbpl.vn hoặc Công báo, tìm "VBHN" + "168/2024"
2. Bộ Pháp điển của Bộ Tư pháp (phapdien.moj.gov.vn): nguồn chính thức, nhưng cần xem đã cập nhật NĐ 238 chưa
3. **Nếu không có: tự hợp nhất thủ công** theo quy trình dưới

### Quy trình tự hợp nhất thủ công
1. Lấy toàn văn NĐ 168 dạng .docx (hoặc copy từ PDF có lớp chữ), lưu thành `hop-nhat-nd-168.docx`.
2. Đọc NĐ 238 từng mục "sửa đổi / bổ sung / bãi bỏ ... Điều X".
3. Thay đổi tương ứng trong file hợp nhất:
   - **sửa đổi**: thay đoạn cũ bằng đoạn mới;
   - **bổ sung**: chèn vào đúng vị trí (ví dụ khoản 8a nằm sau khoản 8);
   - **bãi bỏ**: xóa đoạn, ghi "(đã bãi bỏ)".
4. Ghi mỗi thay đổi vào bảng nhật ký dưới đây, để sau này kiểm tra lại và viết test giai đoạn 5.

| Điều/Khoản trong NĐ 168 | Loại thay đổi | Căn cứ (điều/khoản trong NĐ 238) | Đã kiểm tra |
|---|---|---|---|
| | | | |

## Trước khi tải, kiểm tra

- [ ] Trên trang văn bản, mục "Tình trạng hiệu lực": có văn bản nào **mới hơn** sửa đổi NĐ 168 / NĐ 238 không?
- [ ] File PDF có **lớp chữ** không (bôi đen, copy ra Notepad được, tiếng Việt không bị vỡ font)?
- [ ] Nếu PDF là bản scan, tìm bản .doc/.docx thay thế.
