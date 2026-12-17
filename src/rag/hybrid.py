# Bước 6.2: tìm kiếm lai (hybrid) = tìm theo nghĩa (embedding) + tìm theo từ khóa (BM25), gộp 2 bảng xếp hạng bằng RRF.
# Embedding giỏi câu diễn đạt khác; BM25 giỏi từ khóa chính xác ("mũ bảo hiểm", "nồng độ cồn").
import math
import os
import re
from collections import Counter

RETRIEVALS = ("semantic", "hybrid")
DEFAULT_RETRIEVAL = "hybrid"   # 6.2: chấm tốt hơn semantic (mức phạt 54/69 so với 47/69)
RRF_K = 60          # hằng số RRF phổ biến: hạng 1 được 1/61, hạng 10 được 1/70 -> chênh hạng đầu không quá lớn
WORD_RE = re.compile(r"\w+")


# Cách tìm đang dùng: biến môi trường RETRIEVAL (mặc định DEFAULT_RETRIEVAL); sai tên thì báo lỗi rõ
def retrieval() -> str:
    name = os.getenv("RETRIEVAL") or DEFAULT_RETRIEVAL
    if name not in RETRIEVALS:
        raise RuntimeError(f"RETRIEVAL='{name}' không hợp lệ, chọn một trong: {', '.join(RETRIEVALS)}")
    return name


# Tách từ cho BM25: âm tiết viết thường + cặp âm tiết liền nhau ("mũ bảo hiểm" -> mũ, bảo, hiểm, mũ_bảo, bảo_hiểm)
def tokens(text: str) -> list[str]:
    syl = WORD_RE.findall(text.lower())
    return syl + [f"{a}_{b}" for a, b in zip(syl, syl[1:])]


# BM25 (Okapi): điểm cao khi chunk chứa nhiều từ của câu hỏi, từ càng hiếm trong cả bộ càng được tính nặng
class BM25:
    # Đếm từ của từng chunk 1 lần lúc tạo; k1: mức bão hòa khi 1 từ lặp nhiều lần, b: mức phạt chunk dài
    def __init__(self, ids: list[str], docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.ids, self.k1, self.b = ids, k1, b
        self.tf = [Counter(tokens(d)) for d in docs]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = sum(self.len) / len(self.len)
        df = Counter(t for c in self.tf for t in c)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    # Điểm BM25 của mọi chunk có ít nhất 1 từ của câu hỏi
    def scores(self, query: str) -> dict[str, float]:
        out = {}
        q = set(tokens(query))
        for cid, tf, n in zip(self.ids, self.tf, self.len):
            s = 0.0
            for t in q:
                f = tf.get(t, 0)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * n / self.avg))
            if s > 0:
                out[cid] = s
        return out

    # Mã chunk xếp theo điểm BM25 giảm dần
    def rank(self, query: str) -> list[str]:
        s = self.scores(query)
        return sorted(s, key=lambda c: -s[c])


# Gộp nhiều bảng xếp hạng: mỗi chunk được cộng 1/(RRF_K + hạng) ở mỗi bảng; chỉ dùng HẠNG, không dùng điểm
# (cosine 0..1 và BM25 0..20 khác thang đo, cộng thẳng điểm sẽ lệch)
def rrf(rankings: list[list[str]], k: int = RRF_K) -> list[str]:
    total = Counter()
    for ranking in rankings:
        for pos, cid in enumerate(ranking, start=1):
            total[cid] += 1 / (k + pos)
    return sorted(total, key=lambda c: (-total[c], c))
