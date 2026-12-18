# Test bước 9.1: cấu hình Docker Space trên Hugging Face (không cần Docker)
import re

import yaml

from src.config import ROOT_DIR

DOCKERFILE = (ROOT_DIR / "Dockerfile").read_text(encoding="utf-8")
README = (ROOT_DIR / "README.md").read_text(encoding="utf-8")


# Đọc phần YAML đầu README (HF lấy cấu hình Space ở đây)
def front_matter() -> dict:
    m = re.match(r"---\n(.*?)\n---\n", README, re.S)
    assert m, "README.md phải mở đầu bằng khối YAML giữa 2 dòng ---"
    return yaml.safe_load(m.group(1))


# Space loại Docker, mở cổng 7860
def test_space_is_docker_on_7860():
    cfg = front_matter()
    assert cfg["sdk"] == "docker"
    assert cfg["app_port"] == 7860


# HF giới hạn mô tả ngắn 60 ký tự
def test_short_description_fits():
    assert len(front_matter()["short_description"]) <= 60


# Container chạy bằng user 1000, tạo user trước khi tải model (file model thuộc user)
def test_runs_as_uid_1000():
    assert re.search(r"useradd .*-u 1000 user", DOCKERFILE)
    assert DOCKERFILE.index("USER user") < DOCKERFILE.index("snapshot_download(")


# Mọi COPY sau khi đổi user phải --chown=user (Chroma cần ghi vectorstore/)
def test_copies_owned_by_user():
    after = DOCKERFILE[DOCKERFILE.index("USER user"):]
    copies = re.findall(r"^COPY .*$", after, re.M)
    assert copies and all(c.startswith("COPY --chown=user ") for c in copies)


# Bước 9.4: index dựng lúc build, không lấy vectorstore/ của máy
def test_index_built_not_copied():
    ignore = (ROOT_DIR / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "vectorstore/" in ignore
    assert "vectorstore" not in "".join(re.findall(r"^COPY .*$", DOCKERFILE, re.M))
    assert re.search(r"^RUN python -m src\.indexing\.build_index$", DOCKERFILE, re.M)


# Trước bước dựng index chỉ copy đủ thứ build_index cần (sửa API / giao diện không phải embed lại)
def test_index_layer_before_app_code():
    from src.indexing.build_index import CODE_FILES, ND238_DOCX, ORIGINAL_DOCX
    from src.ingest.loader import SOURCE_DOCX
    before = DOCKERFILE[:DOCKERFILE.index("RUN python -m src.indexing.build_index")]
    copied = re.findall(r"^COPY --chown=user (\S+) \S+$", before, re.M)
    assert "src/" not in copied and "app/" not in copied
    for f in CODE_FILES:
        assert any(f.startswith(c) for c in copied), f
    assert "data/raw/" in copied
    for doc in [SOURCE_DOCX, ND238_DOCX, *ORIGINAL_DOCX]:
        assert doc.exists() and doc.suffix == ".docx", doc
