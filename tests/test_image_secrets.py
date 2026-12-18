# Test bước 8.3: key Gemini chỉ vào container lúc chạy, không nằm trong image (cần Docker đang chạy + image đã build)
import json
import subprocess

import pytest
from dotenv import dotenv_values

from src.config import ROOT_DIR

IMAGE = "trafficbot-api"
ENV_FILE = ROOT_DIR / ".env"


# Chạy lệnh docker, trả (mã thoát, stdout); không có docker -> mã 127
def docker(*args, timeout=120) -> tuple[int, str]:
    try:
        r = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 127, ""
    return r.returncode, r.stdout


# Key thật trong .env; bỏ qua cả file nếu thiếu Docker / image / key
@pytest.fixture(scope="module")
def key() -> str:
    if docker("image", "inspect", IMAGE, timeout=30)[0] != 0:
        pytest.skip(f"Docker chưa chạy hoặc chưa build image {IMAGE}")
    value = (dotenv_values(ENV_FILE) if ENV_FILE.exists() else {}).get("GEMINI_API_KEY") or ""
    if len(value) < 20 or value.startswith("dien_key"):
        pytest.skip("Chưa có key thật trong .env")
    return value


# Trong image không có file .env nào
def test_no_env_file_in_image(key):
    code, out = docker("run", "--rm", "--user", "root", "--entrypoint", "sh", IMAGE, "-c",
                       "find / -name '.env*' -not -path '/proc/*' -not -path '/sys/*' 2>/dev/null")
    assert code == 0
    assert out.strip() == "", f"Có file .env trong image: {out.strip()}"


# Cấu hình image (ENV, lệnh chạy) và lịch sử build không chứa key
def test_key_not_in_image_metadata(key):
    _, inspect = docker("image", "inspect", IMAGE)
    _, history = docker("history", "--no-trunc", IMAGE)
    env_names = [e.split("=", 1)[0] for e in json.loads(inspect)[0]["Config"]["Env"]]
    assert "GEMINI_API_KEY" not in env_names
    leaked = key in inspect or key in history
    assert not leaked, "Key xuất hiện trong docker inspect / docker history"


# Không file nào trong /app chứa key (bỏ qua cache model cho nhanh)
def test_key_not_in_image_files(key):
    code, out = docker("run", "--rm", "-e", f"FIND_ME={key}", "--entrypoint", "sh", IMAGE, "-c",
                       'grep -rlF --exclude-dir=.cache "$FIND_ME" /app; true')
    assert code == 0
    assert out.strip() == "", f"File chứa key: {out.strip()}"


# Có --env-file thì container nhận key; không có thì không
def test_key_only_at_runtime(key):
    check = "import os; print(bool(os.getenv('GEMINI_API_KEY')))"
    _, with_env = docker("run", "--rm", "--env-file", str(ENV_FILE), "--entrypoint", "python", IMAGE, "-c", check)
    _, without = docker("run", "--rm", "--entrypoint", "python", IMAGE, "-c", check)
    assert with_env.strip() == "True"
    assert without.strip() == "False"
