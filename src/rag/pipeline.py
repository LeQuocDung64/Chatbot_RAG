# Bước 1.7: pipeline RAG cơ bản = tìm chunk liên quan (retriever) + nhờ Gemini viết câu trả lời.
import json
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

from pydantic import BaseModel

from src.config import GEMINI_API_KEY, GEMINI_MODEL
from src.indexing.build_index import LAW_TEXT_FILE, LAW_TEXT_OLD_FILE, TRANSITION_FILE, VAN_BAN_RE, get_collection, stale_reasons
from src.indexing.embedder import embed_query
from src.rag.hybrid import BM25, retrieval, rrf
from src.rag.query_expand import expand, expand_on
from src.rag.rerank import CANDIDATES, rerank, rerank_on

TOP_K = 5   # số chunk đưa cho Gemini; 5 x ~850 ký tự ~ 4.000 ký tự ngữ cảnh, đủ mà không loãng
# Bước 2.4: top-1 dưới ngưỡng -> từ chối luôn, không gọi Gemini. Chọn theo đo đạc (18 câu trong luật: thấp nhất 0,522;
# câu khác hẳn chủ đề: 0,30-0,49). Câu ngoài luật nhưng giống chủ đề (0,59-0,65) vẫn để prompt từ chối.
MIN_SCORE = 0.50

NO_INFO = "Không có thông tin trong văn bản được cung cấp."

# Lời dặn hệ thống (system instruction) cho Gemini
SYSTEM_PROMPT = f"""Bạn là trợ lý tra cứu xử phạt vi phạm hành chính về giao thông đường bộ tại Việt Nam.
Quy tắc:
1. CHỈ dựa vào các TÀI LIỆU được cung cấp trong câu hỏi. Không dùng hiểu biết bên ngoài.
2. Nếu tài liệu không chứa câu trả lời, trả lời đúng một câu: "{NO_INFO}"
3. Khi nêu mức phạt, ghi rõ điểm, khoản, Điều và tên văn bản, ví dụ: (điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP).
4. Chú ý loại phương tiện: mỗi Điều áp dụng cho một loại xe (xem tiêu đề Điều trong tài liệu).
   Mức phạt của một điểm nằm ở câu dẫn của khoản chứa điểm đó (dòng "Câu dẫn khoản ..." hoặc dòng mở đầu khoản).
   Nếu câu hỏi KHÔNG nói loại xe (chỉ nói "lái xe", "chạy xe"...) mà tài liệu có quy định cho nhiều loại xe: KHÔNG từ chối;
   trả lời TÁCH theo từng loại xe có trong tài liệu (mỗi loại ghi mức phạt và điểm, khoản, Điều),
   rồi thêm câu cuối: "Bạn nói rõ loại xe để có mức phạt chính xác."
   Câu hỏi ĐÃ nói loại xe ("xe máy" là xe mô tô, xe gắn máy; "ô tô"; "xe đạp"...) thì chỉ trả lời loại xe đó, KHÔNG thêm câu trên.
5. Tài liệu có dòng "Lưu ý: Điều ... sửa đổi, bổ sung Nghị định số ...": mọi Điều, khoản, điểm nhắc tới trong phần đó
   (kể cả trong ngoặc kép) là của Nghị định khác đó, KHÔNG phải của Nghị định 168/2024/NĐ-CP.
   a) Không dùng phần đó làm quy định hay mức phạt của Nghị định 168/2024/NĐ-CP.
   b) Khi nhắc tới một Điều, khoản, điểm trong phần đó, phải ghi tên Nghị định ngay cạnh số Điều, ngay từ CÂU ĐẦU TIÊN.
      Viết: "Điều 7 Nghị định số 100/2019/NĐ-CP đã bị bãi bỏ ...". Không viết: "Có, Điều 7 đã bị bãi bỏ ...".
   c) Nếu câu hỏi không nói rõ Điều đó của văn bản nào, LUÔN thêm 1 câu: "Việc sửa đổi / bãi bỏ này áp dụng cho
      Nghị định số ..., không áp dụng cho Điều cùng số của Nghị định 168/2024/NĐ-CP."
6. Tài liệu có dòng "Hiệu lực riêng: điểm ... CHƯA có hiệu lực": nếu câu trả lời dùng điểm đó thì CÂU ĐẦU TIÊN phải nói
   điểm đó chưa có hiệu lực, có hiệu lực từ ngày nào và căn cứ (khoản ... Điều 53 Nghị định 168/2024/NĐ-CP);
   sau đó mới nêu mức phạt sẽ áp dụng từ ngày đó. Không nói là hiện đang bị phạt.
   Viết: "Hiện chưa bị phạt: điểm k khoản 7 Điều 26 Nghị định 168/2024/NĐ-CP có hiệu lực từ 01/01/2029 (khoản 4 Điều 53).
   Từ ngày đó, mức phạt là ...". Không viết: "Phạt tiền từ ... Tuy nhiên, điểm này chưa có hiệu lực".
   Dòng ghi "hiệu lực theo điều kiện" thì nêu nguyên văn điều kiện đó.
7. Trả lời ngắn gọn bằng tiếng Việt.
8. Trả về JSON: "answer" = câu trả lời; "used" = số thứ tự các TÀI LIỆU [i] đã dùng để trả lời;
   "citations" = các điểm/khoản/Điều đã trích trong answer (dạng "điểm h khoản 2 Điều 7").
   Nếu từ chối: answer = "{NO_INFO}", used = [], citations = [].
9. Tài liệu có phần "QUY ĐỊNH CHUYỂN TIẾP" và "NGUYÊN VĂN TRƯỚC SỬA ĐỔI": nội dung có ghi chú "... bởi Nghị định số
   238/2026/NĐ-CP" là bản ĐÃ SỬA, chỉ áp dụng cho vi phạm từ ngày Nghị định 238 có hiệu lực. Nếu câu hỏi nói vi phạm xảy ra
   TRƯỚC ngày đó: theo Điều 21 Nghị định số 238/2026/NĐ-CP, áp dụng nghị định đang có hiệu lực lúc vi phạm → mức phạt lấy
   từ phần "NGUYÊN VĂN TRƯỚC SỬA ĐỔI" (tìm đúng hành vi trong đó), KHÔNG lấy từ bản đã sửa. Vị trí ghi "bản gốc không có"
   là vị trí mới, không dùng cho vi phạm trước ngày đó. Không tìm thấy hành vi trong bản trước sửa đổi thì trả lời từ chối.
   Điều 21 Nghị định số 238/2026/NĐ-CP không chia khoản: trích đúng "Điều 21 Nghị định số 238/2026/NĐ-CP", không thêm khoản.
   Viết: "Vi phạm xảy ra trước 15/08/2026 nên theo Điều 21 Nghị định số 238/2026/NĐ-CP, áp dụng quy định trước sửa đổi:
   phạt tiền từ ... (điểm ... khoản ... Điều ... Nghị định 168/2024/NĐ-CP, bản trước sửa đổi). Từ 15/08/2026, ...".
   Câu hỏi nói vi phạm từ 15/08/2026 trở đi, hoặc không nói thời điểm: dùng bản đã sửa, không nhắc quy định chuyển tiếp."""

# Câu hỏi có nhắc thời điểm vi phạm: "năm 2025", "tháng 3", "12/5", "trước ngày", "năm ngoái" (bước 2.7)
TIME_RE = re.compile(r"\b(?:19|20)\d{2}\b|tháng \d{1,2}\b|\b\d{1,2}/\d{1,2}\b|trước (?:ngày|khi)|năm ngoái|năm trước",
                     re.IGNORECASE)

# Tiêu đề Điều sửa đổi văn bản KHÁC (Điều 52: "Sửa đổi, bổ sung một số điều của Nghị định số 100/2019/NĐ-CP ...")
AMEND_OTHER_RE = re.compile(r"^Sửa đổi, bổ sung .*?(Nghị định số \d+/\d{4}/NĐ-CP)")


# Mã loại sửa đổi trong metadata -> chữ đọc được
LOAI_TEXT = {"sua_doi": "sửa đổi, bổ sung", "bo_sung": "bổ sung", "bai_bo": "bãi bỏ"}


# Dữ liệu 1 chunk tìm được: điểm cosine, chữ, vị trí, tiêu đề Điều, sửa đổi, câu dẫn khoản
@dataclass
class Hit:
    chunk_id: str
    score: float
    text: str
    tu: str 
    den: str
    source: str
    tieu_de_dieu: dict 
    sua_doi: list
    cau_dan_vi_tri: str = ""
    cau_dan: str = ""
    hieu_luc: list = field(default_factory=list)
    khoan: list = field(default_factory=list)   # các khoản có trong chunk (metadata 2.1)
    diem: list = field(default_factory=list)    # các điểm có trong chunk (metadata 2.1)
    rerank: float | None = None                 # điểm reranker (6.3); None = không chạy reranker

# câu trả lời, các chunk đã đưa vào, thời gian từng bước, chunk Gemini đã dùng + vị trí đã trích (2.3)
@dataclass
class Answer:
    question: str
    answer: str
    hits: list
    timings: dict = field(default_factory=dict)
    used: list = field(default_factory=list)        # mã chunk Gemini nói đã dùng, ví dụ ["c0051"]
    citations: list = field(default_factory=list)   # ví dụ ["điểm h khoản 2 Điều 7"]
    llm_skipped: bool = False                       # True: dưới ngưỡng MIN_SCORE, không gọi Gemini (2.4)
    sources: list = field(default_factory=list)     # nguyên văn luật của từng citation (2.5)
    not_found: list = field(default_factory=list)   # citation không tra được trong văn bản (2.5)
    unverified: list = field(default_factory=list)  # citation không phải vị trí có mặt trong chunk đã đưa (2.6, cảnh báo)
    blocked: list = field(default_factory=list)     # vị trí trong câu trả lời không hề có trong tài liệu (2.6, đã chặn)

    # True nếu câu trả lời là câu từ chối cố định
    @property
    def refused(self) -> bool:
        return self.answer.strip() == NO_INFO

    # Dạng dict để in JSON / trả qua API
    def to_dict(self) -> dict:
        return {"question": self.question, "answer": self.answer, "refused": self.refused,
                "used": self.used, "citations": self.citations, "llm_skipped": self.llm_skipped,
                "sources": self.sources, "not_found": self.not_found,
                "unverified": self.unverified, "blocked": self.blocked,
                "timings": self.timings}


# Khuôn JSON bắt Gemini trả về (bước 2.3)
class LLMOutput(BaseModel):
    answer: str
    used: list[int]         # số thứ tự TÀI LIỆU đã dùng (1..k); từ chối thì []
    citations: list[str]    # vị trí đã trích, ví dụ "điểm h khoản 2 Điều 7"; từ chối thì [] 


# Mở index 1 lần và cảnh báo nếu index đã cũ
@lru_cache(maxsize=1)
def collection():
    col = get_collection()
    for r in stale_reasons(col.metadata or {}):
        print(f"⚠ Index có thể đã cũ: {r}. Build lại: python -X utf8 -m src.indexing.build_index",
              file=sys.stderr)
    return col


# Bước 6.2: chỉ mục BM25 trên đúng các chunk của collection đang dùng, tạo 1 lần (473 chunk: dưới 1 giây)
@lru_cache(maxsize=1)
def bm25_index() -> BM25:
    got = collection().get(include=["documents"])
    return BM25(got["ids"], got["documents"])


# Cosine cao nhất trong các chunk tìm được: dùng cho ngưỡng từ chối MIN_SCORE (hybrid xếp theo RRF nên
# chunk đứng đầu không chắc là chunk có cosine cao nhất)
def best_score(hits: list) -> float:
    return max((h.score for h in hits), default=0.0)


# Tìm k chunk liên quan nhất (Retrieve). semantic: theo cosine; hybrid (6.2): gộp hạng cosine + hạng BM25 bằng RRF.
# Hit.score luôn là cosine (để so ngưỡng), thứ tự trả về mới là thứ tự RRF.
# Bước 6.3: RERANK=on -> lấy CANDIDATES ứng viên rồi để reranker xếp lại, giữ k chunk điểm reranker cao nhất
# Bước 6.5: EXPAND=on -> câu dùng để tìm (embedding + BM25) được ghép thêm cụm từ của luật; reranker vẫn chấm câu gốc
def retrieve(question: str, k: int = TOP_K) -> list[Hit]:
    hybrid, reranked = retrieval() == "hybrid", rerank_on()
    want = max(k, CANDIDATES) if reranked else k
    n = collection().count() if hybrid else want   # hybrid: lấy cosine của mọi chunk để xếp hạng đầy đủ
    search = expand(question) if expand_on() else question
    res = collection().query(query_embeddings=[embed_query(search).tolist()], n_results=n,
                                 include=["documents", "metadatas", "distances"])
    hits = []
    for cid, dist, meta, doc in zip(res["ids"][0], res["distances"][0], res["metadatas"][0],
                                    res["documents"][0]):
        hits.append(Hit(chunk_id=cid, score=1 - dist, text=doc, tu=meta["tu"], den=meta["den"],
                        source=meta["source"],
                        tieu_de_dieu=json.loads(meta["tieu_de_dieu"]),     # metadata lưu dạng JSON (bước 1.6)
                        sua_doi=json.loads(meta["sua_doi"]),
                        cau_dan_vi_tri=meta.get("cau_dan_vi_tri", ""),   # index cũ (1.6) chưa có
                        cau_dan=meta.get("cau_dan", ""),
                        hieu_luc=json.loads(meta.get("hieu_luc", "[]")),    # bước 2.0d
                        khoan=json.loads(meta.get("khoan", "[]")),
                        diem=json.loads(meta.get("diem", "[]"))))
    if hybrid:
        by_id = {h.chunk_id: h for h in hits}
        order = rrf([[h.chunk_id for h in hits], bm25_index().rank(search)])
        hits = [by_id[c] for c in order[:want]]
    if reranked:
        return rerank(question, hits[:want], k)
    return hits[:k]


# Tìm các Điều trong chunk là Điều sửa văn bản khác: {"52": "Nghị định số 100/2019/NĐ-CP"}
def amended_docs(tieu_de_dieu: dict) -> dict:
    return {d: m[1] for d, t in tieu_de_dieu.items() if (m := AMEND_OTHER_RE.match(t or ""))}


# Dòng cảnh báo đặt trước nội dung chunk có Điều sửa văn bản khác (bước 2.0c)
def amend_warning(tieu_de_dieu: dict) -> str:
    return "".join(f"Lưu ý: Điều {d} sửa đổi, bổ sung {doc}. Mọi Điều, khoản, điểm nhắc tới trong phần Điều {d} "
                   f"(kể cả trong ngoặc kép) là của {doc}, KHÔNG phải của Nghị định 168/2024/NĐ-CP.\n"
                   for d, doc in amended_docs(tieu_de_dieu).items())


# Dòng hiệu lực riêng cho điểm trong chunk; code tự so ngày với hôm nay, không để Gemini tự tính (bước 2.0d)
def hieu_luc_lines(rules: list, today: date) -> str:
    out = []
    for r in rules:
        if r["tu_ngay"]:
            d = date.fromisoformat(r["tu_ngay"])
            state = "CHƯA có hiệu lực" if today < d else "đã có hiệu lực"
            out.append(f"Hiệu lực riêng: {r['vi_tri']} {state} (hôm nay {today:%d/%m/%Y}); "
                       f"có hiệu lực từ {d:%d/%m/%Y} theo {r['can_cu']}.")
        else:
            out.append(f"Hiệu lực riêng: {r['vi_tri']} hiệu lực theo điều kiện tại {r['can_cu']}: {r['nguyen_van']}")
    return "".join(line + "\n" for line in out)


# Ghép các chunk thành TÀI LIỆU [1..k] kèm vị trí, tiêu đề Điều, câu dẫn khoản (Augment)
def build_prompt(question: str, hits: list[Hit], today: date | None = None) -> str:
    today = today or date.today()
    parts = []
    for i, h in enumerate(hits, 1):
        titles = "; ".join(f"Điều {d}. {t}" for d, t in h.tieu_de_dieu.items())
        notes = "".join(f"\n(Ghi chú: {n['vi_tri']} được {LOAI_TEXT.get(n['loai'], n['loai'])} bởi {n['can_cu']})"
                        for n in h.sua_doi)
        # Bước 2.0: chunk bắt đầu giữa khoản -> thêm câu dẫn khoản (mức phạt) trước nội dung.
        lead = f"Câu dẫn {h.cau_dan_vi_tri}: {h.cau_dan}\n" if h.cau_dan else ""
        parts.append(f"TÀI LIỆU [{i}]\nVăn bản: {h.source}\nVị trí: từ {h.tu} đến {h.den}\n"
                     f"Thuộc: {titles}\n{amend_warning(h.tieu_de_dieu)}{lead}"
                     f"{hieu_luc_lines(h.hieu_luc, today)}Nội dung:\n{h.text}{notes}")
    context = "\n\n".join(parts)
    tr = transition()
    # Bước 2.7: chỉ khi câu hỏi nhắc thời điểm vi phạm VÀ có nội dung do NĐ 238 sửa -> kèm quy định chuyển tiếp
    # (không nhắc thời điểm thì bỏ, tránh làm rối Gemini; nguyên văn chuyển tiếp vẫn có trong sources do code gắn)
    if tr and TIME_RE.search(question) and any(by_nd238(h.sua_doi) for h in hits):
        d = date.fromisoformat(tr["hieu_luc_tu"])
        context += (f"\n\nQUY ĐỊNH CHUYỂN TIẾP ({tr['vi_tri']} {tr['van_ban']}; Nghị định này có hiệu lực từ "
                    f"{d:%d/%m/%Y}):\n" + "\n".join(tr["nguyen_van"]))
        if old := old_text_block(hits):   # bước 2.7b: bản gốc của các vị trí đã sửa, chỉ dùng cho vi phạm trước ngày đó
            context += (f"\n\nNGUYÊN VĂN TRƯỚC SỬA ĐỔI (Nghị định 168/2024/NĐ-CP bản gốc, chỉ áp dụng cho vi phạm trước "
                        f"{d:%d/%m/%Y}):\n{old}")
    return f"{context}\n\nCÂU HỎI: {question}"


# "điểm h khoản 2 Điều 7 Nghị định 168/2024/NĐ-CP" -> (h, 2, 7)
CITE_PARSE_RE = re.compile(r"(?:điểm ([a-zđ]+) )?(?:khoản (\d+[a-zđ]?) )?Điều (\d+)")


# Đọc bảng tra vị trí -> nguyên văn (build_index ghi ra) 1 lần; index cũ chưa có file thì trả rỗng
@lru_cache(maxsize=1)
def law_text() -> dict:
    if not LAW_TEXT_FILE.exists():
        return {}
    return json.loads(LAW_TEXT_FILE.read_text(encoding="utf-8"))


# Đọc quy định chuyển tiếp NĐ 238 (build_index ghi ra) 1 lần; chưa có file thì trả rỗng (bước 2.7)
@lru_cache(maxsize=1)
def transition() -> dict:
    if not TRANSITION_FILE.exists():
        return {}
    return json.loads(TRANSITION_FILE.read_text(encoding="utf-8"))


# Đọc bảng nguyên văn NĐ 168 bản gốc cho các vị trí bị NĐ 238 sửa (bước 2.7b); chưa có file thì trả rỗng
@lru_cache(maxsize=1)
def law_text_old() -> dict:
    if not LAW_TEXT_OLD_FILE.exists():
        return {}
    return json.loads(LAW_TEXT_OLD_FILE.read_text(encoding="utf-8"))


# Các vị trí bị NĐ 238 đụng tới trong các chunk, bỏ vị trí con khi đã có vị trí cha (giữ thứ tự)
def amended_positions(hits: list[Hit]) -> list[str]:
    keys = list(dict.fromkeys(n["vi_tri"] for h in hits for n in h.sua_doi if "238/2026" in n.get("can_cu", "")))
    return [k for k in keys if not any(k != p and k.endswith(" " + p) for p in keys)]


# Phần "NGUYÊN VĂN TRƯỚC SỬA ĐỔI" đưa vào prompt (bước 2.7b)
def old_text_block(hits: list[Hit]) -> str:
    old, rows = law_text_old(), []
    for k in amended_positions(hits):
        e = old.get(k)
        if e is None:
            continue
        if e["moi"]:
            rows.append(f"- {k}: bản gốc không có (được bổ sung mới bởi Nghị định số 238/2026/NĐ-CP)")
        else:
            rows.append(f"- {k}:\n" + "\n".join(e["cau_dan"] + e["lines"]))
    return "\n".join(rows)


# True nếu danh sách ghi chú có sửa đổi / bổ sung / bãi bỏ bởi NĐ 238
def by_nd238(notes: list) -> bool:
    return any("238/2026" in n.get("can_cu", "") for n in notes)


# Tra nguyên văn cho từng citation: câu dẫn khoản (nếu là điểm) + dòng của vị trí đó + sửa đổi + hiệu lực riêng (2.5)
def source_texts(citations: list[str], hits: list[Hit], dated: bool = False) -> tuple[list[dict], list[str]]:
    old = law_text_old() if dated else {}   # bước 2.7b: câu hỏi nhắc thời điểm -> kèm bản gốc
    law, sources, not_found, seen = law_text(), [], [], set()
    van_ban = m[1] if hits and (m := VAN_BAN_RE.match(hits[0].source)) else ""
    rules = {r["vi_tri"]: r for h in hits for r in h.hieu_luc}
    for c in citations:
        if "Nghị định" in c and "168/2024" not in c:   # vị trí của văn bản khác (ví dụ NĐ 100/2019): không tra
            continue
        m = CITE_PARSE_RE.search(c)
        if not m:
            not_found.append(c)
            continue
        parts = ([f"điểm {m[1]}"] if m[1] else []) + ([f"khoản {m[2]}"] if m[2] else []) + [f"Điều {m[3]}"]
        key = " ".join(parts)
        if key in seen:
            continue
        if key not in law:
            not_found.append(c)
            continue
        seen.add(key)
        khoan = law.get(f"khoản {m[2]} Điều {m[3]}", {}) if m[1] and m[2] else {}
        amended = by_nd238(law[key]["sua_doi"] + khoan.get("sua_doi", []))   # điểm hoặc câu dẫn khoản bị NĐ 238 sửa
        sources.append({"vi_tri": key, "van_ban": van_ban, "cau_dan": khoan.get("lines", []),
                        "noi_dung": law[key]["lines"], "sua_doi": law[key]["sua_doi"],
                        "hieu_luc": [rules[key]] if key in rules else [],
                        "chuyen_tiep": transition() if amended else {},   # bước 2.7
                        "truoc_sua_doi": old.get(key, {})})   # bước 2.7b
    return sources, not_found


# Bước 2.6: vị trí "điểm a, điểm b khoản 2 Điều 6" / "khoản 4 Điều 53" / "Điều 7" trong một đoạn chữ
POS_RE = re.compile(r"((?:điểm [a-zđ]+(?:, | và | hoặc )?)+ )?(?:khoản (\d+[a-zđ]?) )?Điều (\d+)")


# Tách mọi vị trí trong đoạn chữ -> tập khóa, kèm cả cấp cha ("điểm h khoản 2 Điều 7" -> + "khoản 2 Điều 7", "Điều 7")
def positions(text: str) -> set[str]:
    out = set()
    for m in POS_RE.finditer(text):
        dieu = f"Điều {m[3]}"
        out.add(dieu)
        if m[2]:
            out.add(f"khoản {m[2]} {dieu}")
            for d in re.findall(r"điểm ([a-zđ]+)", m[1] or ""):
                out.add(f"điểm {d} khoản {m[2]} {dieu}")
    return out


# Thêm cấp cha cho vị trí có sẵn trong metadata chunk
def with_parents(keys) -> set[str]:
    out = set()
    for k in keys:
        out |= positions(k)
    return out


# Kiểm tra trích dẫn: (vị trí bịa - không có trong tài liệu, citation chưa kiểm chứng - không phải vị trí có trong chunk)
def check_citations(answer: str, citations: list[str], hits: list[Hit], prompt: str) -> tuple[list, list]:
    structural = with_parents([*(p for h in hits for p in h.diem + h.khoan),
                               *(f"Điều {d}" for h in hits for d in h.tieu_de_dieu)])
    allowed = structural | positions(prompt)     # cả vị trí được nhắc tới trong chữ tài liệu / dòng ghi chú
    blocked = sorted(positions(answer + "\n" + "\n".join(citations)) - allowed)
    unverified = []
    for c in citations:
        if "Nghị định" in c and "168/2024" not in c:   # vị trí của văn bản khác: không đòi có trong chunk
            continue
        if positions(c) - structural:   # có vị trí (kể cả cấp cha) không nằm trong chunk đã đưa
            unverified.append(c)
    return blocked, unverified


# Bước 3.4: mỗi lần gọi Gemini tối đa 30 giây; quá tải / hết hạn mức tạm thời thì SDK tự thử lại (2s, 4s, 8s)
LLM_TIMEOUT_MS = 30_000
LLM_ATTEMPTS = 4                                   # gồm cả lần gọi đầu
RETRY_CODES = [408, 429, 500, 502, 503, 504]


# Lỗi khi gọi Gemini, đã phân loại để API trả mã HTTP rõ ràng (bước 3.4)
# kind: "quota" (429), "overloaded" (5xx), "timeout", "config" (key sai / thiếu), "bad_output" (JSON sai khuôn)
class LLMError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


# Bước 9.3: đã có key thật chưa (chỉ trả có / không, không bao giờ trả giá trị key)
def gemini_key_set() -> bool:
    return bool(GEMINI_API_KEY) and not GEMINI_API_KEY.startswith("dien_key")


# Tạo client Gemini 1 lần, bật thử lại có sẵn của SDK (mặc định SDK KHÔNG thử lại)
@lru_cache(maxsize=1)
def get_client():
    from google import genai
    from google.genai import types
    if not gemini_key_set():
        raise LLMError("config", "Chưa có GEMINI_API_KEY: chạy trên máy thì điền vào file .env, "
                                 "trên Hugging Face Spaces thì thêm vào Settings → Secrets")
    retry = types.HttpRetryOptions(attempts=LLM_ATTEMPTS, initial_delay=2, exp_base=2, max_delay=16, jitter=1,
                                   http_status_codes=RETRY_CODES)
    return genai.Client(api_key=GEMINI_API_KEY,
                        http_options=types.HttpOptions(timeout=LLM_TIMEOUT_MS, retry_options=retry))


# Đổi lỗi của SDK / mạng thành LLMError (không lộ traceback, không lộ key)
def to_llm_error(e: Exception) -> LLMError:
    import httpx
    from google.genai import errors
    from pydantic import ValidationError
    if isinstance(e, errors.APIError):
        if e.code == 429:
            return LLMError("quota", f"Gemini báo hết hạn mức tạm thời (429) sau {LLM_ATTEMPTS} lần thử")
        if e.code in (408, 504):
            return LLMError("timeout", f"Gemini không trả lời kịp ({e.code})")
        if e.code >= 500:
            return LLMError("overloaded", f"Gemini đang quá tải ({e.code} {e.status}) sau {LLM_ATTEMPTS} lần thử")
        return LLMError("config", f"Gemini từ chối yêu cầu ({e.code} {e.status}): kiểm tra key / tên model")
    if isinstance(e, httpx.TimeoutException):
        return LLMError("timeout", f"Gemini không trả lời trong {LLM_TIMEOUT_MS // 1000} giây")
    if isinstance(e, (ValidationError, ValueError)):
        return LLMError("bad_output", "Gemini trả về JSON không đúng khuôn")
    return LLMError("overloaded", f"Lỗi kết nối Gemini: {type(e).__name__}")


# Gửi prompt cho Gemini, bắt trả JSON đúng khuôn LLMOutput (bước 2.3)
def generate(prompt: str) -> LLMOutput:
    from google.genai import types
    client = get_client()   # thiếu key -> LLMError("config") ngay
    try:
        resp = client.models.generate_content(
            model=GEMINI_MODEL, contents=prompt,
            config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0.0,
                                               response_mime_type="application/json",
                                               response_schema=LLMOutput),
        )
        if isinstance(resp.parsed, LLMOutput):
            return resp.parsed
        return LLMOutput.model_validate_json(resp.text or "")   # SDK không tự parse được -> tự đọc JSON
    except Exception as e:   # bước 3.4: mọi lỗi Gemini -> LLMError đã phân loại
        raise to_llm_error(e) from e


# Chạy trọn pipeline cho 1 câu hỏi: tìm -> ghép prompt -> Gemini, đo thời gian
def ask(question: str, k: int = TOP_K, min_score: float = MIN_SCORE) -> Answer:
    t0 = time.perf_counter()
    hits = retrieve(question, k)
    t1 = time.perf_counter()
    if best_score(hits) < min_score:   # bước 2.4: không chunk nào đủ liên quan -> từ chối, không gọi Gemini
        return Answer(question, NO_INFO, hits,
                      {"retrieve_ms": round((t1 - t0) * 1000), "llm_ms": 0, "prompt_chars": 0},
                      llm_skipped=True)
    prompt = build_prompt(question, hits)
    out = generate(prompt)
    t2 = time.perf_counter()
    answer = out.answer.strip()
    # Số TÀI LIỆU [i] -> mã chunk; bỏ số ngoài 1..k; từ chối thì không có chunk nào được dùng
    used = [] if answer == NO_INFO else \
        list(dict.fromkeys(hits[i - 1].chunk_id for i in out.used if 1 <= i <= len(hits)))
    citations = [] if answer == NO_INFO else list(dict.fromkeys(c.strip() for c in out.citations if c.strip()))
    blocked, unverified = check_citations(answer, citations, hits, prompt)   # bước 2.6
    if blocked:   # có vị trí bịa -> không đưa câu trả lời ra, từ chối
        answer, used, citations, unverified = NO_INFO, [], [], []
    sources, not_found = source_texts(citations, hits, bool(TIME_RE.search(question)))   # bước 2.5: nguyên văn luật, không qua Gemini
    return Answer(question, answer, hits,
                  {"retrieve_ms": round((t1 - t0) * 1000), "llm_ms": round((t2 - t1) * 1000),
                   "prompt_chars": len(prompt)},
                  used=used, citations=citations, sources=sources, not_found=not_found,
                  unverified=unverified, blocked=blocked)
