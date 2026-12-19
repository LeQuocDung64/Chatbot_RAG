# Bước 1.6: lưu chunk + vector + metadata vào ChromaDB trên đĩa (thư mục vectorstore/).
# index trên đĩa embed 325 chunk mất ~150 giây. Làm 1 lần, lưu lại; khi chatbot
# khởi động chỉ việc mở index (dưới 1 giây) rồi embed câu hỏi (~0,1 giây).
# Mỗi lần chạy sẽ XÓA collection cũ rồi tạo lại từ đầu -> index luôn khớp với file Word hiện tại.
# Bước 6.1: 2 cách cắt chunk, mỗi cách 1 collection riêng; chọn bằng biến môi trường CHUNKING hoặc --chunking.
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from src.config import EMBEDDING_MODEL, RAW_DIR, ROOT_DIR, VECTORSTORE_DIR
from src.indexing.embedder import embed_documents, embed_query
from src.ingest import chunker_khoan
from src.ingest.chunker import CHUNK_OVERLAP, CHUNK_SIZE, block_line, check, make_chunks
from src.ingest.cleaner import clean_blocks, normalize, squash
from src.ingest.docx_open import open_docx
from src.ingest.loader import SOURCE_DOCX, load_docx
from src.ingest.structure import KHOAN_RE, tag_blocks

ADD_BATCH = 100   # số chunk gửi vào Chroma mỗi lần

# Cách cắt -> collection, hàm cắt, hàm kiểm tra, kích thước. "char": theo ký tự (1.4); "khoan": theo Điều/khoản (6.1)
CHUNKINGS = {
    "char": {"collection": "nd168_char1000", "make": make_chunks, "check": lambda ch, bl: check(ch, bl, CHUNK_SIZE),
             "chunk_size": CHUNK_SIZE, "chunk_overlap": CHUNK_OVERLAP},
    "khoan": {"collection": "nd168_khoan", "make": chunker_khoan.make_chunks, "check": chunker_khoan.check,
              "chunk_size": chunker_khoan.MAX_CHARS, "chunk_overlap": 0},
}
DEFAULT_CHUNKING = "khoan"   # 6.1: chấm tốt hơn char (mức phạt 47/69 so với 41/69)


# Cách cắt đang dùng: biến môi trường CHUNKING (mặc định DEFAULT_CHUNKING); sai tên thì báo lỗi rõ
def chunking() -> str:
    name = os.getenv("CHUNKING") or DEFAULT_CHUNKING
    if name not in CHUNKINGS:
        raise RuntimeError(f"CHUNKING='{name}' không hợp lệ, chọn một trong: {', '.join(CHUNKINGS)}")
    return name


# Tên collection Chroma của cách cắt đang dùng
def collection_name() -> str:
    return CHUNKINGS[chunking()]["collection"]


# Mở, tạo DB ChromaDB trong thư mục vectorstore/
def get_client():
    import chromadb
    from chromadb.config import Settings
    VECTORSTORE_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(VECTORSTORE_DIR),
                                     settings=Settings(anonymized_telemetry=False))


# Mở collection đã build; báo lỗi nếu chưa build hoặc khác embedding model
def get_collection(name: str | None = None):
    name = name or collection_name()
    client = get_client()
    try:
        col = client.get_collection(name)
    except Exception as e:  # Chroma báo NotFoundError nếu chưa có collection
        raise RuntimeError(f"Chưa có index '{name}'. Chạy: python -m src.indexing.build_index") from e
    built_model = (col.metadata or {}).get("embedding_model")
    if built_model and built_model != EMBEDDING_MODEL:
        raise RuntimeError(f"Index build bằng model '{built_model}' nhưng đang dùng '{EMBEDDING_MODEL}'. "
                           "Build lại: python -m src.indexing.build_index")
    return col


# Tên thư mục dữ liệu vector của Chroma: 1 UUID, ví dụ "e2217376-d97d-490e-a292-dc8169b30e91"
UUID_DIR_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


# Thư mục UUID không còn segment nào trong chroma.sqlite3 dùng tới (rác từ các lần build cũ).
# Không đọc được DB hoặc DB không có segment nào -> trả rỗng (không xóa gì cho an toàn)
def orphan_dirs(store_dir: Path = VECTORSTORE_DIR) -> list[Path]:
    db = store_dir / "chroma.sqlite3"
    if not db.exists():
        return []
    try:
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)   # chỉ đọc
        try:
            active = {r[0] for r in con.execute("SELECT id FROM segments")}
        finally:
            con.close()
    except sqlite3.Error:
        return []
    if not active:
        return []
    return sorted(d for d in store_dir.iterdir()
                  if d.is_dir() and UUID_DIR_RE.match(d.name) and d.name not in active)


# Xóa các thư mục rác, trả về (số thư mục đã xóa, số MB giải phóng, thư mục không xóa được)
def clean_orphan_dirs(store_dir: Path = VECTORSTORE_DIR) -> tuple[int, float, list[str]]:
    removed, size, failed = 0, 0, []
    for d in orphan_dirs(store_dir):
        n = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        try:
            shutil.rmtree(d)
            removed, size = removed + 1, size + n
        except OSError:   # Windows: file còn bị tiến trình khác mở -> để lần build sau dọn
            failed.append(d.name)
    return removed, size / 1e6, failed


# Phát hiện index cũ: lưu hash SHA-256 của file luật + code vào metadata collection;
# lúc mở index, tính lại và so sánh.
CODE_FILES = ["src/ingest/loader.py", "src/ingest/cleaner.py", "src/ingest/structure.py",
              "src/ingest/chunker.py", "src/ingest/chunker_khoan.py", "src/indexing/build_index.py",
              "src/ingest/docx_open.py"]


# Tính mã SHA-256 của 1 file 
def sha256_file(path: Path) -> str:
    # Hash file nhị phân 
    return hashlib.sha256(path.read_bytes()).hexdigest()


# Tính mã SHA-256 chung của các file code xử lý dữ liệu (bỏ khác biệt CRLF/LF)
def sha256_code(files=CODE_FILES) -> str:
    # Hash chung các file code. Đổi \\r\\n -> \\n trước khi hash
    h = hashlib.sha256()
    for f in files:
        h.update(f.encode())
        h.update((ROOT_DIR / f).read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8"))
    return h.hexdigest()


# Gom (file luật + code) lưu vào metadata của index
def fingerprint() -> dict:
    return {"docx_sha256": sha256_file(SOURCE_DOCX), "code_sha256": sha256_code()}


# So sánh trong index với hiện tại; trả về lý do index đã cũ (rỗng = còn mới)
def stale_reasons(meta: dict) -> list[str]:
    # So metadata của index với file luật + code hiện tại. Trả về danh sách lý do (rỗng = index còn mới).
    reasons = []
    if "docx_sha256" not in meta or "code_sha256" not in meta:
        return ["index tạo bằng phiên bản cũ, chưa có dấu vân tay"]
    if SOURCE_DOCX.exists():
        if sha256_file(SOURCE_DOCX) != meta["docx_sha256"]:
            reasons.append(f"file luật {SOURCE_DOCX.name} đã thay đổi sau lần build {meta.get('built_at', '?')}")
    # Không có file luật -> không kiểm được, bỏ qua.
    if all((ROOT_DIR / f).exists() for f in CODE_FILES) and sha256_code() != meta["code_sha256"]:
        reasons.append("code xử lý dữ liệu (loader/cleaner/structure/chunker/build_index) đã thay đổi")
    return reasons


# Bước 9.6: vector đã embed lưu trong repo, khóa = hash chữ của đoạn -> máy mới (Streamlit Cloud, Docker) không phải
# embed lại. 
VECTOR_CACHE_DIR = ROOT_DIR / "data" / "vectors"


# File vector lưu sẵn của cách cắt đang dùng, ví dụ data/vectors/nd168_khoan.npz
def vector_cache_file() -> Path:
    return VECTOR_CACHE_DIR / f"{collection_name()}.npz"


# Hash SHA-256 của chữ 1 đoạn (khóa tra vector)
def text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Đọc file vector lưu sẵn -> {hash chữ: vector}; không có file / khác embedding model -> rỗng
def load_cached_vectors(path: Path | None = None) -> dict:
    path = path or vector_cache_file()
    if not path.exists():
        return {}
    with np.load(path) as data:
        if str(data["model"]) != EMBEDDING_MODEL:
            return {}
        return dict(zip(data["keys"].tolist(), data["vecs"]))


# Embed các đoạn, đoạn nào đã có vector lưu sẵn (cùng hash chữ) thì dùng lại -> (ma trận vector, số đoạn dùng lại)
def embed_with_cache(texts: list[str], path: Path | None = None) -> tuple[np.ndarray, int]:
    cache = load_cached_vectors(path)
    keys = [text_key(t) for t in texts]
    missing = [i for i, k in enumerate(keys) if k not in cache]
    new = embed_documents([texts[i] for i in missing]) if missing else []
    fresh = dict(zip(missing, new))
    vecs = np.stack([fresh[i] if i in fresh else cache[k] for i, k in enumerate(keys)]).astype(np.float32)
    return vecs, len(texts) - len(missing)


# Ghi file vector lưu sẵn; nội dung y hệt file cũ thì không ghi (tránh git báo file đổi sau mỗi lần build)
def save_cached_vectors(texts: list[str], vecs: np.ndarray, path: Path | None = None) -> bool:
    path = path or vector_cache_file()
    keys = [text_key(t) for t in texts]
    old = load_cached_vectors(path)
    if list(old) == keys and all(np.array_equal(old[k], v) for k, v in zip(keys, vecs)):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, keys=np.array(keys), vecs=vecs.astype(np.float32), model=np.array(EMBEDDING_MODEL))
    return True


# Lập bảng tra (Điều, khoản) -> dòng mở đầu khoản (chứa mức phạt)
def khoan_leads(blocks) -> dict:
    # Luật xử phạt viết kiểu "câu dẫn + danh sách điểm": MỨC PHẠT nằm ở câu dẫn khoản,
    # HÀNH VI nằm ở điểm.
    leads = {}
    for b in blocks:
        if b.dieu is not None and b.khoan and not b.trich_dan and KHOAN_RE.match(b.text):
            leads.setdefault((b.dieu, b.khoan), b)
    return leads


# Tìm câu dẫn khoản cho chunk bắt đầu giữa khoản; trả về (vị trí, nguyên văn) hoặc rỗng
def cau_dan_for(chunk, by_index: dict, leads: dict) -> tuple[str, str]:
    first = by_index[chunk.block_index[0]]
    lead = leads.get((first.dieu, first.khoan))
    if lead is None or lead is first:
        return "", ""
    line = block_line(lead)
    if line in chunk.text:
        return "", ""
    return f"khoản {lead.khoan} Điều {lead.dieu}", line


# Bước 2.0d: Điều "Hiệu lực thi hành" (Điều 53) có khoản cho một số điểm hiệu lực muộn hơn
HIEU_LUC_TITLE_RE = re.compile(r"^Hiệu lực thi hành")
# "có hiệu lực thi hành từ ngày 01 tháng 01 năm 2029 ..." hoặc "có hiệu lực thi hành theo quy định của ..."
HIEU_LUC_RE = re.compile(r"có hiệu lực thi hành (?:từ ngày (\d{1,2}) tháng (\d{1,2}) năm (\d{4})|theo )[^;.]*")
# "điểm k, điểm l khoản 7 Điều 26" / "điểm b khoản 9a Điều 32"
REF_RE = re.compile(r"((?:điểm [a-zđ]+, )*điểm [a-zđ]+) khoản (\d+[a-zđ]?) Điều (\d+)")


# Đọc Điều "Hiệu lực thi hành" -> bảng (Điều, khoản, điểm) -> quy định hiệu lực riêng (nguyên văn khoản)
def hieu_luc_rules(blocks) -> dict:
    rules = {}
    for b in blocks:
        if b.dieu is None or b.trich_dan or not b.khoan or not HIEU_LUC_TITLE_RE.match(b.tieu_de_dieu or ""):
            continue
        start = 0
        for m in HIEU_LUC_RE.finditer(b.text):
            refs_text, start = b.text[start:m.start()], m.end()
            tu_ngay = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m[1] else ""
            for r in REF_RE.finditer(refs_text):
                for diem in re.findall(r"điểm ([a-zđ]+)", r[1]):
                    key = (int(r[3]), r[2], diem)
                    rules.setdefault(key, []).append({
                        "vi_tri": f"điểm {diem} khoản {r[2]} Điều {r[3]}",
                        "can_cu": f"khoản {b.khoan} Điều {b.dieu}",
                        "tu_ngay": tu_ngay,                 # "" = hiệu lực theo điều kiện, không có ngày
                        "nguyen_van": block_line(b)})
    return rules


# Lấy các quy định hiệu lực riêng cho những điểm nằm trong chunk
def hieu_luc_for(chunk, by_index: dict, rules: dict) -> list[dict]:
    out = []
    for i in range(chunk.block_index[0], chunk.block_index[-1] + 1):   # block_index = [khối đầu, khối cuối]
        b = by_index[i]
        if b.trich_dan:
            continue
        for rule in rules.get((b.dieu, b.khoan, b.diem), []):
            if rule not in out:
                out.append(rule)
    return out


# Bước 2.5: bảng tra vị trí -> nguyên văn, lưu cạnh index (build cùng lúc nên luôn khớp)
LAW_TEXT_FILE = VECTORSTORE_DIR / "law_text.json"


# Lập bảng tra "điểm h khoản 2 Điều 7" -> các dòng nguyên văn + ghi chú sửa đổi (gồm cả đoạn trích của điểm đó)
def law_text_map(blocks) -> dict:
    out = {}
    for b in blocks:
        if b.dieu is None:
            continue
        e = out.setdefault(b.vi_tri, {"lines": [], "sua_doi": []})
        e["lines"].append(block_line(b))
        for n in b.sua_doi:
            if n not in e["sua_doi"]:
                e["sua_doi"].append(n)
    return out


# Bước 2.7: quy định chuyển tiếp của NĐ 238 (Điều 21) + ngày hiệu lực (khoản 1 Điều 20), đọc thẳng từ file NĐ 238
ND238_DOCX = RAW_DIR / "nd-238-2026.docx"
TRANSITION_FILE = VECTORSTORE_DIR / "transition.json"
EFFECTIVE_RE = re.compile(r"có hiệu lực thi hành từ ngày (\d{1,2}) tháng (\d{1,2}) năm (\d{4})")


# Đọc Điều "Điều khoản chuyển tiếp" và ngày hiệu lực của NĐ 238 -> dict nguyên văn (rỗng nếu thiếu file)
def transition_rule(docx_path: Path = ND238_DOCX) -> dict:
    if not docx_path.exists():
        return {}
    paras = [t for t in (normalize(p.text) for p in open_docx(docx_path).paragraphs) if t]   # 9.4: chạy được trên Linux
    head = next((i for i, t in enumerate(paras) if re.match(r"^Điều \d+\. Điều khoản chuyển tiếp", t)), None)
    # Ngày hiệu lực: đoạn đầu tiên SAU tiêu đề "Điều N. Hiệu lực thi hành" của chính NĐ 238
    # (bỏ đoạn trích trong ngoặc kép - đó là câu chữ NĐ 238 viết lại cho Điều 53 NĐ 168, có ngày khác)
    hl = next((i for i, t in enumerate(paras) if re.match(r"^Điều \d+\. Hiệu lực thi hành", t)), None)
    eff = next((paras[i] for i in range(hl + 1, len(paras)) if not paras[i].startswith(("\"", "“"))
                and EFFECTIVE_RE.search(paras[i])), None) if hl is not None else None
    if head is None or eff is None:
        return {}
    end = next((i for i in range(head + 1, len(paras)) if re.match(r"^Điều \d+\.", paras[i])), len(paras))
    m = EFFECTIVE_RE.search(eff)
    return {"van_ban": "Nghị định số 238/2026/NĐ-CP", "vi_tri": paras[head].split(".")[0],
            "nguyen_van": paras[head + 1:end], "hieu_luc_tu": f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}",
            "hieu_luc_nguyen_van": eff}


# Gộp toàn bộ chữ (đã bỏ khoảng trắng) để kiểm tra 1 dòng có nằm nguyên văn trong file gốc không
def squash_all(texts) -> str:
    return "|".join(squash(t) for t in texts)


# Bước 2.7b: nguyên văn NĐ 168 BẢN GỐC (trước khi NĐ 238 sửa) cho các vị trí bị NĐ 238 sửa / bổ sung / bãi bỏ
ORIGINAL_DOCX = [RAW_DIR / "nd-168-2024-p1.docx", RAW_DIR / "nd-168-2024-p2.docx"]
LAW_TEXT_OLD_FILE = VECTORSTORE_DIR / "law_text_old.json"


# Đọc bản gốc NĐ 168 bằng đúng loader / cleaner / structure như bản hợp nhất -> danh sách TaggedBlock
def original_blocks() -> list:
    raw = [b for f in ORIGINAL_DOCX for b in load_docx(f, "Nghị định 168/2024/NĐ-CP (bản gốc)")]
    cleaned, _ = clean_blocks(raw)
    return tag_blocks(cleaned)


# Vị trí K + mọi vị trí con của K ("điểm a khoản 3 Điều 42" là con của "khoản 3 Điều 42" và "Điều 42")
def is_within(vi_tri: str, key: str) -> bool:
    return vi_tri == key or vi_tri.endswith(" " + key)


# Với mỗi vị trí bị NĐ 238 đụng tới: nguyên văn bản gốc của vị trí đó + các vị trí con, câu dẫn khoản (nếu là điểm).
# "moi": True = bản gốc không có vị trí này (NĐ 238 bổ sung mới)
def old_law_text(law: dict, old_blocks: list) -> dict:
    amended = [k for k, v in law.items() if any("238/2026" in n["can_cu"] for n in v["sua_doi"])]
    out = {}
    for k in amended:
        lines = [block_line(b) for b in old_blocks if b.dieu is not None and is_within(b.vi_tri, k)]
        m = re.match(r"^điểm \S+ (khoản \S+ Điều \d+)$", k)
        lead = [block_line(b) for b in old_blocks if m and b.vi_tri == m[1]]
        out[k] = {"lines": lines, "cau_dan": lead, "moi": not lines}
    return out


# "Nghị định 168/2024/NĐ-CP (hợp nhất ...)" -> "Nghị định 168/2024/NĐ-CP"
VAN_BAN_RE = re.compile(r"^(Nghị định (?:số )?\d+/\d{4}/NĐ-CP)")


# Liệt kê các khoản và điểm có trong chunk, theo thứ tự, không trùng (bước 2.1)
def khoan_diem_for(chunk, by_index: dict) -> tuple[list[str], list[str]]:
    khoan, diem = [], []
    for i in range(chunk.block_index[0], chunk.block_index[-1] + 1):
        b = by_index[i]
        if b.dieu is None or not b.khoan:   # đoạn trích vẫn tính: nó nằm trong điểm/khoản đó của văn bản này
            continue
        k = f"khoản {b.khoan} Điều {b.dieu}"
        if k not in khoan:
            khoan.append(k)
        if b.diem and b.vi_tri not in diem:
            diem.append(b.vi_tri)
    return khoan, diem


# Đổi metadata của chunk -> dạng Chroma nhận được (list/dict -> chuỗi JSON)
def to_metadata(chunk, cau_dan: tuple[str, str] = ("", ""), hieu_luc: list | None = None,
                khoan_diem: tuple[list, list] = ([], [])) -> dict:
    # Chroma chỉ nhận metadata kiểu str/int/float/bool (không None, không dict)
    d = asdict(chunk)
    return {
        # Bước 2.0: câu dẫn khoản (chỉ dùng khi ghép prompt và hiển thị, KHÔNG embed)
        "cau_dan_vi_tri": cau_dan[0],
        "cau_dan": cau_dan[1],
        # Bước 2.0d: điểm có ngày hiệu lực riêng (Điều 53), JSON list
        "hieu_luc": json.dumps(hieu_luc or [], ensure_ascii=False),
        # Bước 2.1: tên văn bản ngắn + danh sách khoản, điểm có trong chunk (JSON list)
        "van_ban": m[1] if (m := VAN_BAN_RE.match(d["source"])) else d["source"],
        "khoan": json.dumps(khoan_diem[0], ensure_ascii=False),
        "diem": json.dumps(khoan_diem[1], ensure_ascii=False),
        "source": d["source"],
        "tu": d["tu"],
        "den": d["den"],
        "chuong": d["chuong"] or "",
        "dieu": json.dumps(d["dieu"]),                   
        "dieu_dau": d["dieu"][0] if d["dieu"] else 0,
        "tieu_de_dieu": json.dumps(d["tieu_de_dieu"], ensure_ascii=False),
        "sua_doi": json.dumps(d["sua_doi"], ensure_ascii=False),
        "co_sua_doi": bool(d["sua_doi"]),
        "co_trich_dan": d["co_trich_dan"],
        "block_dau": d["block_index"][0],
        "block_cuoi": d["block_index"][-1],
        "so_ky_tu": d["so_ky_tu"],
    }


# Chạy lại toàn bộ pipeline, embed, xóa collection cũ và ghi collection mới vào Chroma
def build() -> tuple[list, np.ndarray, list, list]:
    fp = fingerprint()
    cleaned, _ = clean_blocks(load_docx())
    blocks = tag_blocks(cleaned)
    name, cfg = chunking(), CHUNKINGS[chunking()]
    chunks = cfg["make"](blocks)
    problems = cfg["check"](chunks, blocks)
    if problems:   # không build index từ chunk lỗi
        for p in problems:
            print("  !", p)
        sys.exit(1)
    print(f"Cách cắt: {name} -> collection '{cfg['collection']}'")
    print(f"Chunk: {len(chunks)} (size={cfg['chunk_size']}, overlap={cfg['chunk_overlap']}) | kiểm tra chunk: đạt")

    by_index = {b.index: b for b in blocks}
    leads = khoan_leads(blocks)
    cau_dans = [cau_dan_for(c, by_index, leads) for c in chunks]
    print(f"Câu dẫn khoản: {len(leads)} khoản | chunk bắt đầu giữa khoản, được gắn câu dẫn: "
          f"{sum(bool(v) for v, _ in cau_dans)}")

    rules = hieu_luc_rules(blocks)
    missing = [k for k in rules if not any((b.dieu, b.khoan, b.diem) == k and not b.trich_dan for b in blocks)]
    if missing:   # Điều 53 nhắc tới điểm không có trong văn bản -> đọc sai, dừng
        print("  ! hiệu lực riêng trỏ tới điểm không tồn tại:", missing)
        sys.exit(1)
    hieu_lucs = [hieu_luc_for(c, by_index, rules) for c in chunks]
    print(f"Hiệu lực riêng: {len(rules)} điểm | chunk được gắn: {sum(bool(h) for h in hieu_lucs)}")
    for k, v in rules.items():
        print(f"    {v[0]['vi_tri']:24} từ {v[0]['tu_ngay'] or '(theo điều kiện)'}  ({v[0]['can_cu']})")
    khoan_diems = [khoan_diem_for(c, by_index) for c in chunks]
    print(f"Khoản / điểm gắn vào metadata: {sum(len(k) for k, _ in khoan_diems)} khoản, "
          f"{sum(len(d) for _, d in khoan_diems)} điểm (tính cả lặp do overlap)")

    t0 = time.perf_counter()
    vecs, reused = embed_with_cache([c.text for c in chunks])   # 9.6: dùng lại vector lưu sẵn
    print(f"Embed xong: {vecs.shape} trong {time.perf_counter() - t0:.1f}s "
          f"(dùng lại {reused}/{len(chunks)} vector lưu sẵn trong {vector_cache_file().relative_to(ROOT_DIR).as_posix()})")

    client = get_client()
    if cfg["collection"] in [c.name for c in client.list_collections()]:
        client.delete_collection(cfg["collection"])   # build lại sạch, không lẫn chunk cũ; collection kia giữ nguyên
    col = client.create_collection(
        cfg["collection"],
        # Thêm thông tin build để biết index được tạo bằng model / cách cắt nào.
        metadata={"hnsw:space": "cosine", "embedding_model": EMBEDDING_MODEL, "chunking": name,
                  "chunk_size": cfg["chunk_size"], "chunk_overlap": cfg["chunk_overlap"],
                  "so_chunk": len(chunks), "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                  **fp},   # bước 2.0b: hash file luật + code, đã tính TRƯỚC khi đọc file
    )
    for i in range(0, len(chunks), ADD_BATCH):
        part = chunks[i:i + ADD_BATCH]
        col.add(ids=[c.chunk_id for c in part],
                embeddings=vecs[i:i + ADD_BATCH].tolist(),
                documents=[c.text for c in part],
                metadatas=[to_metadata(c, cd, hl, kd) for c, cd, hl, kd in
                           zip(part, cau_dans[i:i + ADD_BATCH], hieu_lucs[i:i + ADD_BATCH],
                               khoan_diems[i:i + ADD_BATCH])])
    print(f"Đã ghi {col.count()} chunk vào collection '{cfg['collection']}' tại {VECTORSTORE_DIR}")
    law = law_text_map(blocks)
    LAW_TEXT_FILE.write_text(json.dumps(law, ensure_ascii=False), encoding="utf-8")
    print(f"Đã ghi bảng tra nguyên văn: {len(law)} vị trí -> {LAW_TEXT_FILE.name}")
    old = old_law_text(law, original_blocks())
    LAW_TEXT_OLD_FILE.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    print(f"Nguyên văn trước sửa đổi (NĐ 168 bản gốc): {len(old)} vị trí bị NĐ 238 đụng tới, "
          f"{sum(v['moi'] for v in old.values())} vị trí mới bổ sung -> {LAW_TEXT_OLD_FILE.name}")
    tr = transition_rule()
    TRANSITION_FILE.write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
    print(f"Quy định chuyển tiếp: {tr.get('vi_tri', 'KHÔNG TÌM THẤY')} {tr.get('van_ban', '')}, "
          f"NĐ 238 có hiệu lực từ {tr.get('hieu_luc_tu', '?')} -> {TRANSITION_FILE.name}")
    return chunks, vecs, blocks, cau_dans, hieu_lucs, khoan_diems


# Mở lại index từ đĩa và so với dữ liệu vừa tạo (số lượng, chữ, vector, metadata, kết quả tìm)
def verify(chunks: list, vecs: np.ndarray, blocks: list, cau_dans: list, hieu_lucs: list,
           khoan_diems: list) -> list[str]:
    all_pos = {b.vi_tri for b in blocks}
    problems = []
    lines = {block_line(b) for b in blocks}
    stale = stale_reasons(get_collection().metadata)
    if stale:
        problems.append(f"index vừa build đã bị coi là cũ: {stale}")
    col = get_collection()

    # 1) Đủ số lượng, đúng id, text không bị đổi 1 ký tự nào, vector giữ nguyên.
    if col.count() != len(chunks):
        problems.append(f"số chunk trong index {col.count()} != {len(chunks)}")
    got = col.get(ids=[c.chunk_id for c in chunks], include=["documents", "embeddings", "metadatas"])
    by_id = {i: (d, e, m) for i, d, e, m in zip(got["ids"], got["documents"],
                                                got["embeddings"], got["metadatas"])}
    for k, c in enumerate(chunks):
        if c.chunk_id not in by_id:
            problems.append(f"thiếu {c.chunk_id}")
            continue
        doc, emb, meta = by_id[c.chunk_id]
        if doc != c.text:
            problems.append(f"{c.chunk_id}: text trong index khác text gốc")
        if not np.allclose(emb, vecs[k], atol=1e-6):
            problems.append(f"{c.chunk_id}: vector trong index khác vector vừa embed")
        if json.loads(meta["dieu"]) != c.dieu or json.loads(meta["sua_doi"]) != c.sua_doi:
            problems.append(f"{c.chunk_id}: metadata đọc lại không khớp")
        vt, cd = meta["cau_dan_vi_tri"], meta["cau_dan"]
        if (vt, cd) != cau_dans[k]:
            problems.append(f"{c.chunk_id}: câu dẫn đọc lại không khớp")
        if cd and (cd not in lines or not cd.startswith(vt.split()[1] + ".")):
            problems.append(f"{c.chunk_id}: câu dẫn không phải nguyên văn khối luật / sai số khoản")
        kd = (json.loads(meta["khoan"]), json.loads(meta["diem"]))
        if kd != khoan_diems[k]:
            problems.append(f"{c.chunk_id}: khoản/điểm đọc lại không khớp")
        if c.tu.startswith("điểm") and c.tu not in kd[1] or not set(kd[1]) <= all_pos:
            problems.append(f"{c.chunk_id}: danh sách điểm thiếu điểm đầu / có điểm không tồn tại")
        if not meta["van_ban"].startswith("Nghị định") or "(" in meta["van_ban"]:
            problems.append(f"{c.chunk_id}: van_ban không đúng dạng: {meta['van_ban']}")
        hl = json.loads(meta["hieu_luc"])
        if hl != hieu_lucs[k]:
            problems.append(f"{c.chunk_id}: hiệu lực riêng đọc lại không khớp")
        for r in hl:   # nguyên văn đúng khối luật; ngày đọc ra phải có trong nguyên văn
            y, mo, d = r["tu_ngay"].split("-") if r["tu_ngay"] else ("", "", "")
            if r["nguyen_van"] not in lines or (y and f"tháng {mo} năm {y}" not in r["nguyen_van"]):
                problems.append(f"{c.chunk_id}: hiệu lực riêng {r['vi_tri']} không khớp nguyên văn")

    # Bước 2.5: bảng tra nguyên văn đọc lại đúng; mọi dòng là nguyên văn 1 khối luật
    law = json.loads(LAW_TEXT_FILE.read_text(encoding="utf-8"))
    if law != law_text_map(blocks):
        problems.append("bảng tra nguyên văn đọc lại không khớp")
    if any(line not in lines for e in law.values() for line in e["lines"]):
        problems.append("bảng tra nguyên văn có dòng không phải nguyên văn khối luật")
    if not {"điểm h khoản 2 Điều 7", "khoản 2 Điều 7", "khoản 1 Điều 53"} <= law.keys():
        problems.append("bảng tra nguyên văn thiếu vị trí mẫu")
    # Bước 2.7b: mỗi vị trí bị NĐ 238 sửa có bản gốc (hoặc đánh dấu mới), dòng bản gốc là nguyên văn file gốc, không có ghi chú
    law_now = json.loads(LAW_TEXT_FILE.read_text(encoding="utf-8"))
    old = json.loads(LAW_TEXT_OLD_FILE.read_text(encoding="utf-8"))
    amended = {k for k, v in law_now.items() if any("238/2026" in n["can_cu"] for n in v["sua_doi"])}
    raw_old = {normalize(b.text) for f in ORIGINAL_DOCX for b in load_docx(f, "")}
    if set(old) != amended:
        problems.append("bảng bản gốc không khớp danh sách vị trí bị NĐ 238 sửa")
    if any(squash(x) not in squash_all(raw_old) for v in old.values() for x in v["lines"] + v["cau_dan"]):
        problems.append("có dòng bản gốc không nằm trong file NĐ 168 gốc")
    if any("238/2026" in x for v in old.values() for x in v["lines"]):
        problems.append("bản gốc lẫn ghi chú NĐ 238")
    # Bước 2.7: quy định chuyển tiếp đọc lại đúng, ngày đọc ra có trong câu luật gốc
    tr = json.loads(TRANSITION_FILE.read_text(encoding="utf-8"))
    if not tr or tr != transition_rule():
        problems.append("quy định chuyển tiếp NĐ 238 thiếu hoặc đọc lại không khớp")
    else:   # đọc lại ngày từ nguyên văn, so theo số (văn bản viết "tháng 8", không phải "tháng 08")
        m = EFFECTIVE_RE.search(tr["hieu_luc_nguyen_van"])
        if not m or f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" != tr["hieu_luc_tu"] or tr["hieu_luc_tu"] != "2026-08-15":
            problems.append("ngày hiệu lực NĐ 238 không khớp nguyên văn")

    # 2) Top 5 tìm qua Chroma phải trùng với tính tay (vecs @ q). So theo ĐIỂM (lệch <= 1e-4): 2 chunk gần bằng điểm
    # thì Chroma (tìm xấp xỉ HNSW) có thể đổi thứ tự của chúng, đó không phải lỗi index (bước 6.1)
    for q in ["Xe máy không đội mũ bảo hiểm phạt bao nhiêu?", "Ô tô vượt đèn đỏ bị phạt thế nào?"]:
        qv = embed_query(q)
        scores = vecs @ qv
        exact = [chunks[i].chunk_id for i in np.argsort(-scores)[:5]]
        res = col.query(query_embeddings=[qv.tolist()], n_results=5)
        got = [1 - d for d in res["distances"][0]]
        if not np.allclose(got, np.sort(scores)[::-1][:5], atol=1e-4):
            problems.append(f"top 5 của Chroma {res['ids'][0]} khác tính tay {exact} cho: {q}")
    return problems


# Chạy bước 1.6: build index, kiểm tra, thử 1 truy vấn
def main() -> None:
    if "--chunking" in sys.argv:     # --chunking khoan: build collection của cách cắt đó
        os.environ["CHUNKING"] = sys.argv[sys.argv.index("--chunking") + 1]
        chunking()                   # sai tên -> dừng ngay, trước khi embed
    if "--clean-only" in sys.argv:   # chỉ dọn thư mục rác, không build lại
        report_clean()
        return
    chunks, vecs, blocks, cau_dans, hieu_lucs, khoan_diems = build()
    problems = verify(chunks, vecs, blocks, cau_dans, hieu_lucs, khoan_diems)
    print(f"\nKiểm tra mở lại index từ đĩa: {'đạt' if not problems else 'LỖI'}")
    for p in problems:
        print("  !", p)
    if problems:
        sys.exit(1)
    report_clean()   # index mới đã kiểm tra đạt -> dọn thư mục vector của các lần build cũ
    if save_cached_vectors([c.text for c in chunks], vecs):   # 9.6: chỉ lưu khi index đã kiểm tra đạt
        print(f"Đã lưu vector vào {vector_cache_file().relative_to(ROOT_DIR).as_posix()} (nhớ commit file này)")

    col = get_collection()
    print(f"Thông tin collection: {col.metadata}")
    q = "Xe máy không đội mũ bảo hiểm phạt bao nhiêu?"
    res = col.query(query_embeddings=[embed_query(q).tolist()], n_results=3,
                    include=["documents", "metadatas", "distances"])
    print(f"\nThử truy vấn qua Chroma: {q}")
    for cid, dist, meta, doc in zip(res["ids"][0], res["distances"][0], res["metadatas"][0],
                                    res["documents"][0]):
        print(f"  {1 - dist:.3f}  {cid}  {meta['tu']} -> {meta['den']}")
        print(f"         {doc[:120]}...")


# In kết quả dọn thư mục rác trong vectorstore/
def report_clean() -> None:
    removed, mb, failed = clean_orphan_dirs()
    print(f"Dọn vectorstore/: xóa {removed} thư mục vector cũ ({mb:.1f} MB)"
          + (f", chưa xóa được {len(failed)} (đang bị mở, lần sau dọn)" if failed else ""))


if __name__ == "__main__":
    main()
