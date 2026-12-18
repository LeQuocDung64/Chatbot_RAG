# Bước 9.4: mở file Word có tên mục trong zip dùng dấu "\" (file NĐ 238 tải về như vậy). Windows tự đổi "\" thành "/"
import io
import zipfile
from pathlib import Path


# Mở file .docx; tên mục sai chuẩn thì đổi "\" -> "/" trên bản sao trong RAM (nội dung giữ nguyên từng byte)
def open_docx(path: Path):
    from docx import Document
    with zipfile.ZipFile(path) as src:
        infos = src.infolist()
        if not any("\\" in i.orig_filename for i in infos):
            return Document(str(path))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
            for i in infos:
                dst.writestr(i.orig_filename.replace("\\", "/"), src.read(i))
    buf.seek(0)
    return Document(buf)
