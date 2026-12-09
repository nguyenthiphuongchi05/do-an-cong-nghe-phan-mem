"""Đăng ký địa chỉ webhook với payOS (chạy 1 lần, sau khi đã điền khóa trong .env).

Cách dùng:  python payos_setup.py https://ten-mien-cong-khai/don-hang/payos-webhook
Địa chỉ phải truy cập được từ Internet (ví dụ dùng ngrok khi chạy ở máy cá nhân)."""
import sys

import config  # noqa: F401 - nạp file .env
from utils import payos_service

if len(sys.argv) != 2:
    sys.exit(__doc__)
if not payos_service.is_enabled():
    sys.exit("Chưa cấu hình payOS: điền PAYOS_CLIENT_ID, PAYOS_API_KEY, PAYOS_CHECKSUM_KEY trong .env "
             "và chạy pip install -r requirements.txt")
payos_service._get_client().webhooks.confirm(sys.argv[1])
print("Đã gửi yêu cầu xác nhận webhook:", sys.argv[1])
