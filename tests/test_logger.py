# Bước 7.1: test ghi / đọc log JSONL (dùng tmp_path)
import threading

from src.utils import logger

FIELDS = {"time", "question", "status", "retrieve_ms", "llm_ms", "total_ms", "refused", "llm_skipped", "error"}


# Bản ghi có đủ trường; request lỗi để trống thời gian từng bước
def test_make_record_fields():
    ok = logger.make_record("Không đội mũ bảo hiểm?", 3700, retrieve_ms=480, llm_ms=3200, refused=False,
                            llm_skipped=False)
    assert set(ok) == FIELDS
    assert (ok["status"], ok["total_ms"], ok["retrieve_ms"], ok["llm_ms"], ok["error"]) == (200, 3700, 480, 3200, None)
    assert ok["time"][:2] == "20" and "T" in ok["time"]   # dạng ISO, có múi giờ
    err = logger.make_record("x", 900, 503, error="overloaded")
    assert (err["status"], err["retrieve_ms"], err["llm_ms"], err["refused"]) == (503, None, None, None)


# Ghi 2 lần -> 2 dòng nối đuôi, tiếng Việt giữ nguyên (không thành \u...)
def test_write_appends_utf8(tmp_path):
    path = tmp_path / "sub" / "requests.jsonl"   # thư mục chưa có -> tự tạo
    assert logger.write_record(logger.make_record("mũ bảo hiểm", 1), path)
    assert logger.write_record(logger.make_record("nồng độ cồn", 2), path)
    text = path.read_text(encoding="utf-8")
    assert text.count("\n") == 2 and "mũ bảo hiểm" in text
    assert [r["question"] for r in logger.read_records(path)] == ["mũ bảo hiểm", "nồng độ cồn"]


# Đọc bỏ qua dòng hỏng (ví dụ server tắt giữa lúc ghi), file chưa có -> list rỗng
def test_read_skips_broken_lines(tmp_path):
    path = tmp_path / "requests.jsonl"
    assert logger.read_records(path) == []
    path.write_text('{"question": "a"}\n{"question": \n{"question": "b"}\n', encoding="utf-8")
    assert [r["question"] for r in logger.read_records(path)] == ["a", "b"]


# Không ghi được (đường dẫn là thư mục) -> trả False, không ném lỗi làm hỏng request
def test_write_failure_does_not_raise(tmp_path, capsys):
    assert logger.write_record(logger.make_record("x", 1), tmp_path) is False
    assert "Không ghi được log" in capsys.readouterr().out


# Biến môi trường REQUEST_LOG đổi file log; không có thì dùng logs/requests.jsonl
def test_log_file_env(monkeypatch, tmp_path):
    monkeypatch.delenv("REQUEST_LOG", raising=False)
    assert logger.log_file() == logger.LOG_FILE and logger.LOG_FILE.name == "requests.jsonl"
    monkeypatch.setenv("REQUEST_LOG", str(tmp_path / "a.jsonl"))
    logger.write_record(logger.make_record("x", 1))
    assert len(logger.read_records()) == 1 and (tmp_path / "a.jsonl").exists()


# Nhiều thread ghi cùng lúc -> đủ số dòng, dòng nào cũng đọc được
def test_concurrent_writes(tmp_path):
    path = tmp_path / "requests.jsonl"
    threads = [threading.Thread(target=logger.write_record, args=(logger.make_record(f"câu {i}", i), path))
               for i in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r["total_ms"] for r in logger.read_records(path)) == list(range(50))
