# Test bước 9.2: start.sh chạy API nội bộ + Streamlit trong 1 container (không cần Docker)
import re

import yaml

from src.config import ROOT_DIR

SCRIPT_PATH = ROOT_DIR / "start.sh"
SCRIPT = SCRIPT_PATH.read_text(encoding="utf-8")
DOCKERFILE = (ROOT_DIR / "Dockerfile").read_text(encoding="utf-8")


# Cổng Space khai trong README
def app_port() -> int:
    readme = (ROOT_DIR / "README.md").read_text(encoding="utf-8")
    return yaml.safe_load(re.match(r"---\n(.*?)\n---\n", readme, re.S).group(1))["app_port"]


# Lấy giá trị đứng sau 1 cờ trong dòng lệnh của script
def flag(cmd: str, name: str) -> str:
    line = next(l for l in SCRIPT.splitlines() if l.startswith(cmd))
    return re.search(rf"{re.escape(name)}\s+(\S+)", line).group(1)


# Xuống dòng kiểu LF (CRLF làm bash lỗi) và .gitattributes giữ LF khi checkout trên Windows
def test_lf_line_endings():
    assert b"\r" not in SCRIPT_PATH.read_bytes()
    assert "*.sh text eol=lf" in (ROOT_DIR / ".gitattributes").read_text(encoding="utf-8")


# API chỉ nghe nội bộ, đúng cổng giao diện gọi tới
def test_api_internal_only():
    assert flag("uvicorn", "--host") == "127.0.0.1"
    assert flag("uvicorn", "--port") == "8000"
    ui = (ROOT_DIR / "app" / "streamlit_app.py").read_text(encoding="utf-8")
    assert '"http://127.0.0.1:8000"' in ui   # API_URL mặc định của giao diện


# Giao diện mở ra ngoài đúng cổng Space
def test_ui_on_space_port():
    assert flag("streamlit", "--server.address") == "0.0.0.0"
    assert int(flag("streamlit", "--server.port")) == app_port()
    assert f"EXPOSE {app_port()}" in DOCKERFILE


# Chờ API /health rồi mới bật giao diện; 1 tiến trình chết thì thoát
def test_waits_for_api_then_watches_both():
    assert SCRIPT.index("/health") < SCRIPT.index("streamlit run")
    assert "wait -n" in SCRIPT


# Image mặc định chạy start.sh
def test_dockerfile_runs_start_script():
    assert 'CMD ["bash", "start.sh"]' in DOCKERFILE
    assert re.search(r"^COPY --chown=user start\.sh \.$", DOCKERFILE, re.M)

