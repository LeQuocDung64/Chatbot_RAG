# Test bước 8.2: docker-compose.yml 
import re

import yaml

from src.config import ROOT_DIR

COMPOSE = yaml.safe_load((ROOT_DIR / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]
DOCKERFILE = (ROOT_DIR / "Dockerfile").read_text(encoding="utf-8")


# Có đủ 2 service, dùng chung 1 image
def test_two_services_share_image():
    assert set(SERVICES) == {"api", "ui"}
    assert SERVICES["api"]["image"] == SERVICES["ui"]["image"]
    assert "build" in SERVICES["api"]


# Giao diện gọi API bằng tên service
def test_ui_calls_api_by_service_name():
    assert SERVICES["ui"]["environment"]["API_URL"] == "http://api:8000"


# Streamlit phải nghe 0.0.0.0 (config.toml đặt 127.0.0.1)
def test_ui_listens_all_interfaces():
    cmd = SERVICES["ui"]["command"]
    assert cmd[cmd.index("--server.address") + 1] == "0.0.0.0"
    assert cmd[cmd.index("--server.port") + 1] == "8501"


# Giao diện chờ API heal, và API có healthcheck gọi /health
def test_ui_waits_for_healthy_api():
    assert SERVICES["ui"]["depends_on"]["api"]["condition"] == "service_healthy"
    assert "/health" in " ".join(SERVICES["api"]["healthcheck"]["test"])


# Key chỉ vào lúc chạy qua env_file, không ghi thẳng trong compose
def test_key_from_env_file_only():
    assert SERVICES["api"]["env_file"] == ".env"
    assert "GEMINI_API_KEY" not in (ROOT_DIR / "docker-compose.yml").read_text(encoding="utf-8")


# Theme Streamlit phải có trong image
def test_streamlit_config_in_image():
    assert re.search(r"^COPY (--chown=\S+ )?\.streamlit/ \.streamlit/$", DOCKERFILE, re.M)
