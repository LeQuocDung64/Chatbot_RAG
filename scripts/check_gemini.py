"""Kiểm tra: đọc được key từ .env và gọi được Gemini.

Chạy từ thư mục gốc project:
    python -m scripts.check_gemini
"""
import sys

from google import genai

from src.config import GEMINI_API_KEY, GEMINI_MODEL


def main() -> None:
    # Kiểm tra key TRƯỚC khi gọi API -> lỗi rõ ràng, dễ hiểu
    if not GEMINI_API_KEY or GEMINI_API_KEY.startswith("dien_key"):
        sys.exit("Chưa có GEMINI_API_KEY. Hãy copy .env.example thành .env và điền key.")

    # Chỉ in 4 ký tự cuối để xác nhận đã đọc được key, KHÔNG in cả key
    print(f"Đã đọc key: ...{GEMINI_API_KEY[-4:]}")
    print(f"Model: {GEMINI_MODEL}")

    client = genai.Client(api_key=GEMINI_API_KEY)
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents="Trả lời đúng 1 câu tiếng Việt: Luật giao thông đường bộ dùng để làm gì?",
    )
    print("Gemini trả lời:", response.text)


if __name__ == "__main__":
    main()
