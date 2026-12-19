# Test bước 9.5: chạy trên Streamlit Community Cloud (gọi thẳng API trong tiến trình, tự dựng index, key từ Secrets)
import re
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).parents[1]
UI = str(ROOT / "app" / "streamlit_app.py")
sys.path.insert(0, str(ROOT / "app"))
import cloud_app  # noqa: E402


# Tên gói trong 1 file requirements (bỏ comment, phiên bản, link)
def packages(path: Path) -> set[str]:
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            names.add(re.split(r"[<>=@ ;\[]", line)[0].strip().lower())
    return names


# Bản cloud có đủ thư viện như bản máy (trừ thứ chỉ dùng để chạy server / test)
def test_cloud_requirements_cover_root():
    missing = packages(ROOT / "requirements.txt") - {"uvicorn", "pytest"} - packages(ROOT / "app" / "requirements.txt")
    assert not missing


# torch cài bản CPU từ link wheel cố định, có cả Python 3.12 và 3.13
def test_cloud_torch_is_cpu_wheel():
    lines = [l for l in (ROOT / "app" / "requirements.txt").read_text(encoding="utf-8").splitlines()
             if l.startswith("torch")]
    assert len(lines) == 2
    for py in ("312", "313"):
        line = next(l for l in lines if f"cp{py}" in l)
        assert "download.pytorch.org/whl/cpu/" in line and "%2Bcpu" in line and "manylinux" in line
        assert f'python_version == "{py[0]}.{py[1:]}"' in line


# Key trong Secrets -> biến môi trường; có sẵn biến môi trường thì giữ nguyên
@pytest.mark.parametrize("env, secret, expected", [(None, "khoa-secret", "khoa-secret"),
                                                    ("khoa-env", "khoa-secret", "khoa-env"),
                                                    (None, None, None)])
def test_load_secret_key(monkeypatch, env, secret, expected):
    if env:
        monkeypatch.setenv("GEMINI_API_KEY", env)
    else:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(cloud_app.st, "secrets", {"GEMINI_API_KEY": secret} if secret else {})
    cloud_app.load_secret_key()
    assert cloud_app.os.environ.get("GEMINI_API_KEY") == expected


# Index đủ và mới -> không cần dựng; index cũ hoặc thiếu file nguyên văn -> phải dựng
def test_index_problems(monkeypatch, tmp_path):
    from src.indexing import build_index
    monkeypatch.setattr(build_index, "stale_reasons", lambda meta: [])
    assert cloud_app.index_problems() == []
    monkeypatch.setattr(build_index, "stale_reasons", lambda meta: ["code đã thay đổi"])
    assert cloud_app.index_problems() == ["code đã thay đổi"]
    monkeypatch.setattr(build_index, "TRANSITION_FILE", tmp_path / "transition.json")
    assert cloud_app.index_problems() == ["thiếu transition.json"]


# Có index thì không gọi build; thiếu thì gọi build_index.main, lỗi kiểm tra -> báo lỗi, trả lại sys.argv
def test_ensure_index(monkeypatch):
    from src.indexing import build_index
    calls = []
    monkeypatch.setattr(build_index, "main", lambda: calls.append(list(sys.argv)))
    monkeypatch.setattr(cloud_app, "index_problems", lambda: [])
    cloud_app.ensure_index.clear()
    assert cloud_app.ensure_index() == "có sẵn" and calls == []

    monkeypatch.setattr(cloud_app, "index_problems", lambda: ["thiếu transition.json"])
    monkeypatch.setattr(sys, "argv", ["app.py", "--server.port", "8501"])
    cloud_app.ensure_index.clear()
    assert cloud_app.ensure_index() == "vừa dựng" and calls == [["app.py"]]   # cờ của Streamlit không lọt vào
    assert sys.argv == ["app.py", "--server.port", "8501"]

    def fail():
        raise SystemExit(1)
    monkeypatch.setattr(build_index, "main", fail)
    cloud_app.ensure_index.clear()
    with pytest.raises(RuntimeError, match="không đạt"):
        cloud_app.ensure_index()
    assert sys.argv == ["app.py", "--server.port", "8501"]
    cloud_app.ensure_index.clear()


# API_URL=direct: giao diện gọi /ask qua TestClient trong bộ nhớ, không gửi HTTP
def test_direct_mode_uses_in_process_api(monkeypatch):
    import fastapi.testclient
    import requests
    calls = []

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"answer": "Phạt tiền từ 400.000 đồng đến 600.000 đồng.", "refused": False, "citations": [],
                    "sources": [], "not_found": [], "latency_ms": {"retrieve_ms": 1, "llm_ms": 1, "total_ms": 2}}

    class FakeClient:
        def __init__(self, app, raise_server_exceptions=True):
            calls.append(("init", raise_server_exceptions))

        def __enter__(self):
            calls.append(("enter",))
            return self

        def post(self, path, json):
            calls.append(("post", path, json))
            return FakeResponse()

    monkeypatch.setattr(fastapi.testclient, "TestClient", FakeClient)
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("không được gọi HTTP"))
    monkeypatch.setenv("API_URL", "direct")
    at = AppTest.from_file(UI, default_timeout=60).run()
    assert calls == [("init", False), ("enter",)]   # model nạp ngay khi mở trang, trước câu hỏi đầu
    at.chat_input[0].set_value("Xe máy không đội mũ bảo hiểm phạt bao nhiêu?").run()
    assert not at.exception
    assert "**400.000 đồng**" in at.chat_message[1].markdown[0].value
    at.chat_input[0].set_value("Hỏi câu thứ hai").run()   # model chỉ nạp 1 lần
    assert calls[:2] == [("init", False), ("enter",)]
    assert [c for c in calls if c[0] == "post"] == [
        ("post", "/ask", {"question": "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"}),
        ("post", "/ask", {"question": "Hỏi câu thứ hai"})]
    assert sum(c[0] == "init" for c in calls) == 1
