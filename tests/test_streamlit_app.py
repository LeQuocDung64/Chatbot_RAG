# Bước 4.1: test giao diện chat bằng AppTest (chạy script Streamlit trong bộ nhớ, không mở trình duyệt).
# requests.post được thay bằng bản giả: không cần server API, không gọi Gemini.
from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parents[1] / "app" / "streamlit_app.py")   # AppTest tính đường dẫn tương đối theo thư mục tests/
ANSWER = "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP)."


# Thay requests.post bằng hàm giả, ghi lại URL và JSON đã gửi
@pytest.fixture
def fake_api(monkeypatch):
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            pass

        def __init__(self, question):
            self.question = question

        def json(self):
            if "phở" in self.question:   # câu ngoài phạm vi -> từ chối
                return {"answer": "Không có thông tin trong văn bản được cung cấp.", "refused": True, "citations": []}
            return {"answer": ANSWER, "refused": False, "citations": ["điểm h khoản 2 Điều 7"]}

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

    at.chat_input[0].set_value("Cách nấu phở bò ngon").run()   # câu thứ 2: lịch sử vẫn còn, từ chối hiện khung thông báo
    assert [m.name for m in at.chat_message] == ["user", "assistant", "user", "assistant"]
    assert at.chat_message[3].info[0].value == "Không có thông tin trong văn bản được cung cấp."
    assert len(fake_api) == 2


def test_clear_button_empties_history(fake_api):
    at = AppTest.from_file(APP).run()
    at.chat_input[0].set_value("Xe máy không đội mũ bảo hiểm phạt bao nhiêu?").run()
    assert len(at.chat_message) == 2
    at.sidebar.button[0].click().run()
    assert len(at.chat_message) == 0 and at.session_state.messages == []
