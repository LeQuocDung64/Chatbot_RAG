# Bước 7.2: đọc log request (logs/requests.jsonl, bước 7.1) và in bảng latency p50 / p95 dạng markdown.
# Chạy: python -X utf8 -m eval.latency  [file_log]
import argparse
import math
import sys
from collections import Counter
from pathlib import Path

from src.utils.logger import log_file, read_records

STEPS = {"retrieve_ms": "Tìm kiếm", "llm_ms": "Gemini", "total_ms": "Tổng"}
MIN_FOR_P95 = 20   # ít hơn 20 request thì p95 gần như = request chậm nhất, chưa tin được


# Phân vị q (0-100), nội suy tuyến tính giữa 2 giá trị kề nhau (giống numpy.percentile); p50 = trung vị
def percentile(values: list, q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    pos = (len(s) - 1) * q / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


# Chia request thành nhóm: thành công có gọi Gemini, từ chối sớm (không gọi Gemini); request lỗi để riêng
def groups(records: list[dict]) -> dict[str, list[dict]]:
    ok = [r for r in records if r.get("status") == 200]
    return {"Tất cả (thành công)": ok,
            "Có gọi Gemini": [r for r in ok if not r.get("llm_skipped")],
            "Từ chối sớm (không gọi Gemini)": [r for r in ok if r.get("llm_skipped")]}


# p50 / p95 của 1 bước trong 1 nhóm, đơn vị ms
def stats(records: list[dict], step: str) -> tuple[float | None, float | None]:
    ms = [r[step] for r in records if r.get(step) is not None]
    return percentile(ms, 50), percentile(ms, 95)


# Ô bảng: 3374 ms -> "3.37 s", dưới 1 s giữ ms; không có số -> "-"
def cell(ms: float | None) -> str:
    if ms is None:
        return "-"
    return f"{ms / 1000:.2f} s" if ms >= 1000 else f"{round(ms)} ms"


# Bảng markdown: mỗi nhóm 1 dòng, mỗi bước 2 cột p50 / p95
def table(records: list[dict]) -> str:
    head = ["Nhóm", "Số request"] + [f"{name} {p}" for name in STEPS.values() for p in ("p50", "p95")]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for label, rs in groups(records).items():
        cells = [cell(v) for step in STEPS for v in stats(rs, step)]
        lines.append("| " + " | ".join([label, str(len(rs))] + cells) + " |")
    return "\n".join(lines)


# Dòng tóm tắt: tổng request, tỉ lệ từ chối, request lỗi theo loại, khoảng thời gian của log
def summary(records: list[dict]) -> list[str]:
    ok = groups(records)["Tất cả (thành công)"]
    errors = Counter(f"{r.get('status')} {r.get('error')}" for r in records if r.get("status") != 200)
    refused = sum(1 for r in ok if r.get("refused"))
    times = sorted(r["time"] for r in records if r.get("time"))
    out = [f"Tổng: {len(records)} request ({len(ok)} thành công, {sum(errors.values())} lỗi)"]
    if times:
        out.append(f"Từ {times[0]} đến {times[-1]}")
    if ok:
        out.append(f"Từ chối: {refused}/{len(ok)} ({refused / len(ok):.1%})")
    if errors:
        out.append("Lỗi: " + ", ".join(f"{k} x{n}" for k, n in errors.most_common()))
    if len(ok) < MIN_FOR_P95:
        out.append(f"Chú ý: mới {len(ok)} request thành công (< {MIN_FOR_P95}), p95 chưa đáng tin")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tính latency p50 / p95 từ log request")
    parser.add_argument("file", nargs="?", type=Path, help="file log JSONL (mặc định logs/requests.jsonl hoặc REQUEST_LOG)")
    args = parser.parse_args(argv)
    path = args.file or log_file()
    records = read_records(path)
    if not records:
        print(f"Không có request nào trong {path}. Chạy API rồi hỏi vài câu trước.", file=sys.stderr)
        return 1
    print(f"Log: {path}")
    print("\n".join(summary(records)))
    print()
    print(table(records))
    return 0


if __name__ == "__main__":
    sys.exit(main())
