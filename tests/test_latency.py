# Bước 7.2: test tính p50 / p95 từ log với bản ghi giả (không cần server, không gọi Gemini)
import json

import numpy as np
import pytest

from eval import latency


# Bản ghi giả giống dòng log của bước 7.1
def rec(total, retrieve=100, llm=None, status=200, refused=False, skipped=False, error=None, time="2026-12-18T10:00:00+07:00"):
    llm = total - retrieve if llm is None and status == 200 and not skipped else (0 if skipped else llm)
    ok = status == 200
    return {"time": time, "question": "q", "status": status, "retrieve_ms": retrieve if ok else None,
            "llm_ms": llm if ok else None, "total_ms": total, "refused": refused if ok else None,
            "llm_skipped": skipped if ok else None, "error": error}


# Khớp numpy.percentile (nội suy tuyến tính); p50 = trung vị; list rỗng -> None
@pytest.mark.parametrize("values", [[5], [1, 2], [3, 1, 2], list(range(1, 21)), [100, 3000, 3200, 3400, 9000]])
@pytest.mark.parametrize("q", [0, 50, 95, 100])
def test_percentile_matches_numpy(values, q):
    assert latency.percentile(values, q) == pytest.approx(np.percentile(values, q))


def test_percentile_empty():
    assert latency.percentile([], 50) is None


# 20 số 1..20: p50 = 10.5, p95 = 19.05 (không phải 20 = số lớn nhất)
def test_percentile_known_values():
    v = list(range(1, 21))
    assert (latency.percentile(v, 50), latency.percentile(v, 95)) == (10.5, pytest.approx(19.05))


# Chia nhóm: lỗi bị loại, từ chối sớm tách khỏi câu có gọi Gemini
def test_groups():
    rs = [rec(3000), rec(4000), rec(150, skipped=True, refused=True), rec(900, status=503, error="overloaded")]
    g = latency.groups(rs)
    assert [len(v) for v in g.values()] == [3, 2, 1]


# Ô bảng: >= 1 s ghi giây 2 số lẻ, dưới 1 s ghi ms, không có -> "-"
def test_cell():
    assert (latency.cell(3374), latency.cell(146), latency.cell(None)) == ("3.37 s", "146 ms", "-")


# Bảng: đúng số dòng / cột, số p50 đúng; nhóm rỗng ghi "-"
def test_table():
    t = latency.table([rec(3000), rec(5000)]).splitlines()
    assert len(t) == 2 + 3 and all(line.count("|") == 9 for line in t)
    # llm p50 = (2900 + 4900) / 2 = 3900; p95 = 2900 + 0,95 x 2000 = 4800; tổng p50 = 4000, p95 = 4900
    assert t[2] == "| Tất cả (thành công) | 2 | 100 ms | 100 ms | 3.90 s | 4.80 s | 4.00 s | 4.90 s |"
    assert t[4] == "| Từ chối sớm (không gọi Gemini) | 0 | - | - | - | - | - | - |"


# Tóm tắt: đếm lỗi theo loại, tỉ lệ từ chối, cảnh báo khi ít request
def test_summary():
    rs = [rec(3000, time="2026-12-18T10:00:00+07:00"), rec(150, skipped=True, refused=True, time="2026-12-18T11:00:00+07:00"),
          rec(900, status=429, error="quota"), rec(800, status=429, error="quota")]
    s = latency.summary(rs)
    assert s[0] == "Tổng: 4 request (2 thành công, 2 lỗi)"
    assert s[1] == "Từ 2026-12-18T10:00:00+07:00 đến 2026-12-18T11:00:00+07:00"
    assert "Từ chối: 1/2 (50.0%)" in s and "Lỗi: 429 quota x2" in s
    assert any(line.startswith("Chú ý: mới 2 request") for line in s)
    assert not any("Chú ý" in line for line in latency.summary([rec(3000)] * 20))


# main(): đọc file chỉ định, in bảng; file rỗng / không có -> mã 1
def test_main(tmp_path, capsys):
    path = tmp_path / "requests.jsonl"
    assert latency.main([str(path)]) == 1
    path.write_text("".join(json.dumps(rec(t), ensure_ascii=False) + "\n" for t in (3000, 4000)), encoding="utf-8")
    assert latency.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "Tổng: 2 request (2 thành công, 0 lỗi)" in out and "| Có gọi Gemini | 2 |" in out
