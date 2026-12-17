# Bước 4.1-4.3: test giao diện chat bằng AppTest (chạy script Streamlit trong bộ nhớ, không mở trình duyệt).
# requests.post được thay bằng bản giả: không cần server API, không gọi Gemini.
from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parents[1] / "app" / "streamlit_app.py")   # AppTest tính đường dẫn tương đối theo thư mục tests/
SOURCE = {"vi_tri": "điểm h khoản 2 Điều 7", "van_ban": "Nghị định 168/2024/NĐ-CP",
          "cau_dan": ["2. Phạt tiền từ 400.000 đồng đến 600.000 đồng đối với người điều khiển xe thực hiện một trong các hành vi vi phạm sau đây:"],
          "noi_dung": ["h) Không đội “mũ bảo hiểm cho người đi mô tô, xe máy”;"], "sua_doi": [], "hieu_luc": [],
          "chuyen_tiep": None, "truoc_sua_doi": None}
ANSWER = "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP)."
LATENCY = {"retrieve_ms": 85, "llm_ms": 2150, "total_ms": 2300}


# Thay requests.post bằng hàm giả, ghi lại URL và JSON đã gửi
@pytest.fixture
def fake_api(monkeypatch):
    calls = []

    class FakeResponse:
        status_code, ok = 200, True

        def __init__(self, question):
            self.question = question

        def json(self):
            if "phở" in self.question:   # câu ngoài phạm vi -> từ chối, không gọi Gemini
                return {"answer": "Không có thông tin trong văn bản được cung cấp.", "refused": True, "citations": [],
                        "latency_ms": {"retrieve_ms": 80, "llm_ms": 0, "total_ms": 82}}
            return {"answer": ANSWER, "refused": False, "citations": ["điểm h khoản 2 Điều 7"], "sources": [SOURCE],
                    "not_found": [], "latency_ms": LATENCY}

    def fake_post(url, json, timeout):
        calls.append((url, json))
        return FakeResponse(json["question"])

    monkeypatch.setattr(requests, "post", fake_post)
    return calls


def test_first_screen_has_chat_input(fake_api):
    at = AppTest.from_file(APP).run()
    assert not at.exception
    assert len(at.chat_input) == 1 and len(at.chat_message) == 0   # chưa hỏi gì: chưa có tin nhắn
    assert fake_api == []


def test_ask_shows_answer_and_keeps_history(fake_api, monkeypatch):
    monkeypatch.setenv("API_URL", "http://api.test:9000/")
    at = AppTest.from_file(APP).run()
    at.chat_input[0].set_value("Xe máy không đội mũ bảo hiểm phạt bao nhiêu?").run()
    assert not at.exception
    assert fake_api == [("http://api.test:9000/ask", {"question": "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"})]
    assert [m.name for m in at.chat_message] == ["user", "assistant"]
    reply = at.chat_message[1]
    assert "**400.000 đồng**" in reply.markdown[0].value                     # số tiền tô đậm
    assert ":blue-badge[điểm h khoản 2 Điều 7]" in reply.markdown[1].value   # trích dẫn thành nhãn
    box = reply.expander[0]                                                   # 4.2: khung nguyên văn
    assert box.label == "Xem nguyên văn: điểm h khoản 2 Điều 7 · Nghị định 168/2024/NĐ-CP"
    assert box.markdown[0].value.startswith("2\\. Phạt tiền từ 400.000 đồng")
    assert reply.caption[-1].value == "⏱️ 2,3 giây · tìm kiếm 85 ms · Gemini 2150 ms"   # 4.3: thời gian xử lý

    at.chat_input[0].set_value("Cách nấu phở bò ngon").run()   # câu thứ 2: lịch sử vẫn còn, từ chối hiện khung thông báo
    assert [m.name for m in at.chat_message] == ["user", "assistant", "user", "assistant"]
    assert at.chat_message[3].info[0].value == "Không có thông tin trong văn bản được cung cấp."
    assert len(at.chat_message[3].expander) == 0                             # từ chối: không có khung nguyên văn
    assert at.chat_message[3].caption[0].value == "⏱️ 0,1 giây · tìm kiếm 80 ms · không gọi Gemini"
    assert len(at.chat_message[1].expander) == 1                             # vẽ lại lịch sử: khung câu 1 vẫn còn
    assert len(fake_api) == 2


def test_clear_button_empties_history(fake_api):
    at = AppTest.from_file(APP).run()
    at.chat_input[0].set_value("Xe máy không đội mũ bảo hiểm phạt bao nhiêu?").run()
    assert len(at.chat_message) == 2
    at.sidebar.button[0].click().run()
    assert len(at.chat_message) == 0 and at.session_state.messages == []


# Bước 4.3: phản hồi lỗi giả (mã HTTP + JSON) như API thật trả về
class ErrorResponse:
    ok = False

    def __init__(self, status_code, body):
        self.status_code, self.body = status_code, body

    def json(self):
        if self.body is None:   # lỗi không phải JSON
            raise ValueError("not json")
        return self.body


ERROR_CASES = [   # (cách API hỏng, chữ phải có trong khung đỏ, dòng chi tiết)
    (requests.ConnectionError("refused"), "Không kết nối được máy chủ API (http://127.0.0.1:8000)", None),
    (requests.ConnectTimeout("connect"), "Không kết nối được máy chủ API", None),
    (requests.ReadTimeout("read"), "API không trả lời sau 120 giây", None),
    (ErrorResponse(503, {"kind": "overloaded", "message": "Gemini đang quá tải (503 UNAVAILABLE) sau 4 lần thử"}),
     "Gemini đang quá tải", "Chi tiết: Gemini đang quá tải (503 UNAVAILABLE) sau 4 lần thử"),
    (ErrorResponse(429, {"kind": "quota", "message": "Gemini báo hết hạn mức tạm thời (429) sau 4 lần thử"}),
     "Đã hết lượt gọi Gemini miễn phí", "Chi tiết: Gemini báo hết hạn mức tạm thời (429) sau 4 lần thử"),
    (ErrorResponse(422, {"detail": []}), "Câu hỏi không hợp lệ: cần từ 3 đến 500 ký tự", None),
    (ErrorResponse(500, None), "Máy chủ API gặp lỗi (HTTP 500)", None),
]


@pytest.mark.parametrize("failure, text, detail", ERROR_CASES,
                         ids=["no-server", "connect-timeout", "read-timeout", "503", "429", "422", "500-html"])
def test_api_errors_show_friendly_message(monkeypatch, failure, text, detail):
    monkeypatch.delenv("API_URL", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)   # không để .env thật đổi API_URL

    def broken_post(url, json, timeout):
        if isinstance(failure, Exception):
            raise failure
        return failure

    monkeypatch.setattr(requests, "post", broken_post)
    at = AppTest.from_file(APP).run()
    at.chat_input[0].set_value("Xe máy không đội mũ bảo hiểm phạt bao nhiêu?").run()
    assert not at.exception                                                   # không còn traceback trên màn hình
    reply = at.chat_message[1]
    assert text in reply.error[0].value
    assert [c.value for c in reply.caption] == ([detail] if detail else [])
    at.chat_input[0].set_value("Hỏi lại lần nữa").run()                     # lỗi vẫn nằm trong lịch sử khi vẽ lại
    assert len(at.chat_message) == 4 and text in at.chat_message[1].error[0].value
