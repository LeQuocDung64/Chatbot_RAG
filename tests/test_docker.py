# Test bước 8.1: Dockerfile và .dockerignore (không cần chạy Docker)
import re

from src.config import ROOT_DIR

DOCKERFILE = (ROOT_DIR / "Dockerfile").read_text(encoding="utf-8")
IGNORE = (ROOT_DIR / ".dockerignore").read_text(encoding="utf-8").splitlines()


# .env không được gửi vào lúc build
def test_env_not_in_image():
    assert ".env" in IGNORE and ".env.*" in IGNORE
    assert not re.search(r"^COPY\s+\.\s", DOCKERFILE, re.M)   # không COPY cả thư mục
    assert ".env" not in DOCKERFILE.replace(".dockerignore", "")


# Model tải sẵn phải trùng model mặc định trong config
def test_preloads_default_embedding_model():
    from src import config
    assert f"SentenceTransformer('{config.EMBEDDING_MODEL}'" in DOCKERFILE


# Tải model trước rồi mới bật chế độ offline
def test_offline_after_download():
    assert DOCKERFILE.index("snapshot_download(") < DOCKERFILE.index("ENV HF_HUB_OFFLINE=1")


# Chỉ tải 1 bản trọng số (bản safetensors trùng nội dung làm image nặng thêm 2,27 GB)
def test_downloads_single_weights_file():
    line = next(l for l in DOCKERFILE.splitlines() if "snapshot_download(" in l)
    assert "allow_patterns" in line and "pytorch_model.bin" in line and "safetensors" not in line


# Mọi đường dẫn COPY đều có thật và không bị .dockerignore loại
def test_copy_sources_exist():
    sources = re.findall(r"^COPY\s+(?:--chown=\S+\s+)?(\S+)\s+\S+$", DOCKERFILE, re.M)
    assert sources
    for s in sources:
        assert (ROOT_DIR / s).exists(), s
        assert s.rstrip("/") + "/" not in IGNORE and s not in IGNORE, s


# API phải nghe 0.0.0.0 ->  máy ngoài container mới gọi được
def test_api_listens_all_interfaces():
    import yaml   # 9.2: Dockerfile chạy start.sh, lệnh API riêng nằm ở service api của compose
    cmd = yaml.safe_load((ROOT_DIR / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["api"]["command"]
    assert "src.api.main:app" in cmd and cmd[cmd.index("--host") + 1] == "0.0.0.0"
