# Sổ tay lệnh & bài học

> Ghi lại các lệnh đã dùng trong project, kèm ý nghĩa và lỗi đã gặp.
> Thêm vào sau mỗi giai đoạn.

---

## 1. Môi trường ảo (venv)

| Lệnh | Ý nghĩa |
|---|---|
| `python -m venv .venv` | Tạo môi trường ảo trong thư mục `.venv` (chỉ làm 1 lần) |
| `.\.venv\Scripts\Activate.ps1` | Bật venv. Đầu dòng hiện `(.venv)` là thành công |
| `deactivate` | Tắt venv (không xóa gì, thư viện vẫn còn) |
| `pip install -r requirements.txt` | Cài tất cả thư viện trong file requirements |
| `python -m pip install --upgrade pip` | Nâng cấp pip (không bắt buộc) |
| `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` | Cho phép PowerShell chạy script kích hoạt venv (chỉ làm 1 lần nếu bị chặn) |

**Ghi nhớ:**
- Mở terminal mới thì phải bật lại venv. Nếu không, chạy code sẽ báo `ModuleNotFoundError`.
- Mẹo: VS Code → `Ctrl+Shift+P` → **Python: Select Interpreter** → chọn `.venv`, từ đó terminal mới tự bật venv.
- Các lệnh `git` không cần venv.

---

## 2. Biến môi trường và API key

| Lệnh | Ý nghĩa |
|---|---|
| `Copy-Item .env.example .env` | Tạo file `.env` từ file mẫu |
| `python -m scripts.check_gemini` | Kiểm tra đọc được key và gọi được Gemini |

**Quy tắc:**
- Key thật **chỉ** nằm trong `.env`. File `.env.example` chỉ chứa giá trị mẫu, và file này **được commit**.
- Giá trị trong `.env` **ghi đè** giá trị mặc định trong `src/config.py`.
- Key lộ ở bất kỳ đâu ngoài `.env` (chat, ảnh chụp, file khác) thì coi như đã lộ: vào AI Studio xóa key cũ và tạo key mới.
- Chạy bằng `python -m scripts.xxx` từ thư mục gốc, **không** dùng `python scripts/xxx.py`. Kiểu sau làm Python không tìm thấy package `src`.

### Xử lý dữ liệu luật
| Lệnh | Ý nghĩa |
|---|---|
| `python -m scripts.merge_nd168` | Ghép NĐ 168 phần 1 + 2 → `data/raw/hop-nhat-nd-168.docx`, tự kiểm tra đủ Điều 1–55 |
| `python -m scripts.merge_nd168 --force` | Ghi đè file hợp nhất. **Mất hết sửa tay**, chỉ dùng khi muốn làm lại từ đầu |

---

## 3. Git (dòng lệnh)

### Cấu hình (1 lần cho cả máy)
| Lệnh | Ý nghĩa |
|---|---|
| `git config --global user.name "Le Quoc Dung"` | Tên tác giả gắn vào mọi commit |
| `git config --global user.name` | Xem tên đang dùng |
| `git config --show-origin --get-all user.name` | Xem tên được cấu hình ở file nào |

### Tạo repo và đẩy lên GitHub (1 lần cho mỗi project)
| Lệnh | Ý nghĩa |
|---|---|
| `git init` | Biến thư mục thành repo Git. Chạy lại cũng không mất gì ("Reinitialized...") |
| `git branch -M main` | Đổi tên nhánh hiện tại thành `main` (nên làm trước lần push đầu) |
| `git remote add origin <url>` | Đặt tên `origin` cho địa chỉ repo GitHub |
| `git remote -v` | Xem remote đã nối |
| `git push -u origin main` | Đẩy nhánh `main` lên, `-u` để lần sau chỉ cần `git push` |

### Dùng hằng ngày
| Lệnh | Ý nghĩa |
|---|---|
| `git status` | Xem file nào thay đổi / chưa commit. **Luôn chạy trước khi `git add`** |
| `git add .` | Stage tất cả thay đổi |
| `git commit -m "message"` | Tạo commit |
| `git push` | Đẩy commit lên GitHub |
| `git log --oneline` | Xem lịch sử commit rút gọn |
| `git check-ignore .env` | Kiểm tra file có bị `.gitignore` bỏ qua không (in ra tên file = đã bị bỏ qua) |

---

## 4. Sourcetree

| Việc | Cách làm |
|---|---|
| Mở repo có sẵn trên máy | Tab mới → **Add** (không phải Clone) → chọn thư mục |
| Stage | **Stage All** (= `git add .`) |
| Commit | Gõ message ở ô dưới → **Commit** |
| Thêm remote | Nút **⚙ Settings** (góc phải) → tab **Remotes** → **Add** |
| Push | Nút **Push** → chọn `origin` → tick nhánh → tick **Track** → **Push** |
| Xem lịch sử | Mục **History** bên trái |
| Thanh menu bị ẩn | Bấm **≡** góc trên bên phải |

**Không bao giờ tick "Force Push"** khi chưa hiểu rõ, vì nó ghi đè lịch sử trên GitHub.

---

## 5. Lỗi đã gặp và cách sửa

| Lỗi | Nguyên nhân | Cách sửa |
|---|---|---|
| `Chưa có GEMINI_API_KEY...` | Điền key vào `.env.example` thay vì `.env` | Chuyển key sang `.env`, trả `.env.example` về giá trị mẫu |
| `404 NOT_FOUND ... gemini-2.5-flash is no longer available to new users` | Model cũ không còn cấp cho tài khoản mới. 404 nghĩa là key đã đúng, chỉ sai tên model | Đổi `GEMINI_MODEL=gemini-3.5-flash-lite` trong `.env` |
| Sourcetree: `Cannot Clone Into Non-Empty Folder` | Dùng **Clone** (GitHub → máy) trong khi code đã có trên máy | Dùng **Add** + `git init` + push (máy → GitHub) |
| PDF không copy được chữ | PDF ký số trên vanban.chinhphu.vn là **bản scan** (mỗi trang 1 ảnh) | Lấy bản Word trên **Công báo** (congbao.chinhphu.vn) |
| File `.docx` thực chất vẫn là `.doc` | Chỉ **đổi đuôi** file, không đổi định dạng (magic bytes vẫn `D0 CF 11 E0`) | Mở bằng Word → **Save As → Word Document (.docx)** |
| Khoản 1 Điều 46 mất số "1." khi đọc bằng Python | Word dùng **đánh số tự động**: số chỉ hiện trên màn hình, không nằm trong text | Script `fix_auto_numbering` đổi thành số gõ tay. Khi dán vào Word luôn chọn **Keep Text Only** |
| Tác giả commit hiện `YONG\PC` | Chưa cấu hình `user.name`, Git lấy tên máy | `git config --global user.name "..."`, rồi mở lại tab Sourcetree |

**Đọc traceback:** xem **dòng cuối cùng** (lỗi gì) và **dòng thuộc code của mình** (lỗi ở đâu). Các dòng trong `site-packages` là bên trong thư viện, thường bỏ qua.
