# Bước 2.8: dữ liệu luật giả nhỏ dùng chung cho các test (không đọc Word thật, không gọi Gemini)
import pytest

from src.ingest.cleaner import CleanBlock
from src.ingest.structure import tag_blocks

ND238 = "Nghị định số 238/2026/NĐ-CP"
SOURCE = "Nghị định 168/2024/NĐ-CP (hợp nhất sửa đổi của Nghị định 238/2026/NĐ-CP)"

# Một "nghị định" thu nhỏ: chương, Điều xử phạt (câu dẫn khoản + điểm), Điều sửa văn bản khác có đoạn trích, Điều hiệu lực
LAW = [
    "Chương I",
    "QUY ĐỊNH CHUNG",
    "Điều 6. Xử phạt người điều khiển xe ô tô",
    "1. Phạt tiền từ 400.000 đồng đến 600.000 đồng đối với người điều khiển xe thực hiện một trong các hành vi vi phạm sau đây:",
    "a) Không chấp hành hiệu lệnh, chỉ dẫn của biển báo hiệu;",
    "b) Dừng xe không sát theo lề đường phía bên phải;",
    "2. Phạt tiền từ 800.000 đồng đến 1.000.000 đồng đối với người điều khiển xe thực hiện một trong các hành vi vi phạm sau đây:",
    "m) Chở trẻ em dưới 10 tuổi ngồi cùng hàng ghế với người lái xe;",
    "Điều 52. Sửa đổi, bổ sung một số điều của Nghị định số 100/2019/NĐ-CP",
    "1. Sửa đổi khoản 3 Điều 7 như sau:",
    "“3. Nội dung trích dẫn của văn bản khác",
    "a) Điểm trích dẫn của văn bản khác.”",
    "2. Khoản sau đoạn trích.",
    "Điều 53. Hiệu lực thi hành",
    "1. Nghị định này có hiệu lực thi hành từ ngày 01 tháng 01 năm 2025.",
    "4. Quy định tại điểm k, điểm l khoản 7 Điều 26 của Nghị định này có hiệu lực thi hành từ ngày 01 tháng 01 năm 2029.",
]
# Ghi chú sửa đổi gắn cho khối "m)" (index 7)
NOTES = {7: [{"loai": "sua_doi", "can_cu": f"khoản 2 Điều 2 {ND238}"}]}


@pytest.fixture
def blocks():
    clean = [CleanBlock(i, t, SOURCE, NOTES.get(i, [])) for i, t in enumerate(LAW)]
    return tag_blocks(clean)


@pytest.fixture
def by_vi_tri(blocks):
    return {b.vi_tri: b for b in blocks}
