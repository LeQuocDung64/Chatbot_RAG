# Test bước 9.6: vector lưu sẵn trong repo, khóa = hash chữ của đoạn (máy mới không phải embed lại)
import numpy as np
import pytest

from src.config import EMBEDDING_MODEL, ROOT_DIR
from src.indexing import build_index as bi


# Embed giả: vector suy ra từ chữ, ghi lại những đoạn đã phải embed
@pytest.fixture
def fake_embed(monkeypatch):
    calls = []

    def embed(texts):
        calls.append(list(texts))
        return np.array([[len(t), sum(map(ord, t)) % 97, 1.0] for t in texts], dtype=np.float32)

    monkeypatch.setattr(bi, "embed_documents", embed)
    return calls


# Chưa có file -> embed hết; lưu xong -> lần sau dùng lại hết, không embed
def test_reuse_after_save(tmp_path, fake_embed):
    path = tmp_path / "v.npz"
    texts = ["Điều 6. Phạt tiền", "điểm a khoản 9", "khoản 11"]
    vecs, reused = bi.embed_with_cache(texts, path)
    assert reused == 0 and fake_embed == [texts]
    assert bi.save_cached_vectors(texts, vecs, path)
    again, reused = bi.embed_with_cache(texts, path)
    assert reused == 3 and len(fake_embed) == 1
    assert np.array_equal(again, vecs) and again.dtype == np.float32


# Chữ đổi 1 ký tự (kể cả dấu câu) -> chỉ embed lại đúng đoạn đó
def test_changed_text_is_embedded_again(tmp_path, fake_embed):
    path = tmp_path / "v.npz"
    texts = ["Phạt tiền từ 400.000 đồng", "đến 600.000 đồng"]
    bi.save_cached_vectors(texts, bi.embed_with_cache(texts, path)[0], path)
    changed = ["Phạt tiền từ 400.000 đồng.", "đến 600.000 đồng"]
    _, reused = bi.embed_with_cache(changed, path)
    assert reused == 1 and fake_embed[-1] == ["Phạt tiền từ 400.000 đồng."]


# Nội dung không đổi -> không ghi lại file (git không báo thay đổi)
def test_save_skips_identical(tmp_path, fake_embed):
    path = tmp_path / "v.npz"
    texts = ["a", "b"]
    vecs, _ = bi.embed_with_cache(texts, path)
    assert bi.save_cached_vectors(texts, vecs, path)
    before = path.read_bytes()
    assert not bi.save_cached_vectors(texts, vecs, path)
    assert path.read_bytes() == before
    assert bi.save_cached_vectors(texts, vecs + 1, path)   # vector khác -> ghi


# File của embedding model khác -> bỏ qua, embed lại
def test_other_model_ignored(tmp_path, fake_embed):
    path = tmp_path / "v.npz"
    np.savez_compressed(path, keys=np.array([bi.text_key("a")]), vecs=np.ones((1, 3), np.float32),
                        model=np.array("model-khac"))
    assert bi.load_cached_vectors(path) == {}
    assert bi.embed_with_cache(["a"], path)[1] == 0


# File trong repo: đúng model, đủ 473 đoạn, vector chuẩn hóa, khớp đúng chữ các đoạn trong index hiện tại
def test_repo_cache_matches_index():
    path = bi.vector_cache_file()
    assert path.parent == ROOT_DIR / "data" / "vectors"
    cache = bi.load_cached_vectors(path)
    assert len(cache) == 473
    col = bi.get_collection()
    docs = col.get(include=["documents"])["documents"]
    assert {bi.text_key(d) for d in docs} == set(cache)
    norms = np.linalg.norm(np.stack(list(cache.values())), axis=1)
    assert np.allclose(norms, 1, atol=1e-5)
    with np.load(path) as data:
        assert str(data["model"]) == EMBEDDING_MODEL and data["vecs"].dtype == np.float32


# Docker copy file vector trước bước dựng index
def test_dockerfile_copies_vectors_before_build():
    lines = (ROOT_DIR / "Dockerfile").read_text(encoding="utf-8").splitlines()
    copy = next(i for i, l in enumerate(lines) if "data/vectors/" in l and l.startswith("COPY"))
    build = next(i for i, l in enumerate(lines) if "src.indexing.build_index" in l)
    assert copy < build
