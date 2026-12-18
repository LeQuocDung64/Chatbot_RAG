#!/usr/bin/env bash
# Bước 9.2: HF Spaces chạy 1 container, mở 1 cổng -> API chạy nội bộ cổng 8000, giao diện Streamlit mở cổng 7860
set -uo pipefail

uvicorn src.api.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!

# Chờ API nạp xong model + index (tối đa 300 giây) rồi mới mở giao diện
api_ready() {
  python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" 2>/dev/null
}
for _ in $(seq 1 300); do
  api_ready && break
  kill -0 "$API_PID" 2>/dev/null || { echo "API dừng khi đang khởi động" >&2; exit 1; }
  sleep 1
done
api_ready || { echo "API không sẵn sàng sau 300 giây" >&2; kill "$API_PID"; exit 1; }

streamlit run app/streamlit_app.py --server.address 0.0.0.0 --server.port 7860 &
UI_PID=$!

# Dừng container thì dừng cả 2; 1 trong 2 chết thì thoát để HF khởi động lại
trap 'kill "$API_PID" "$UI_PID" 2>/dev/null' TERM INT
wait -n
code=$?
kill "$API_PID" "$UI_PID" 2>/dev/null
exit "$code"
