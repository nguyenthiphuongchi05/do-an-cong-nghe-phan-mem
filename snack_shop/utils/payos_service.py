"""Thanh toán qua cổng payOS (https://payos.vn): tạo link/QR VietQR thật, xác nhận đã thanh toán.

Bật bằng cách điền 3 khóa trong .env (lấy ở kênh thanh toán trên https://my.payos.vn):
    PAYOS_CLIENT_ID=...   PAYOS_API_KEY=...   PAYOS_CHECKSUM_KEY=...
Chưa điền khóa (hoặc chưa `pip install payos`) thì ẩn lựa chọn chuyển khoản, chỉ còn thanh toán khi nhận hàng (COD).

Luồng: khách chọn chuyển khoản -> tạo link payOS -> khách quét QR trên trang payOS -> payOS báo lại bằng
  (1) webhook gọi vào /thanh-toan/payos-webhook (cần địa chỉ web công khai, ví dụ ngrok), và/hoặc
  (2) khi khách quay lại web, server hỏi payOS trạng thái link (chạy được cả trên localhost).
"""
import os
import time

try:  # không bắt buộc cài: thiếu thư viện thì tự dùng QR mô phỏng
    from payos import PayOS
    from payos.types import CreatePaymentLinkRequest
except Exception:  # noqa: BLE001
    PayOS = None
    CreatePaymentLinkRequest = None

_client = None


def is_enabled():
    return bool(PayOS and os.environ.get("PAYOS_CLIENT_ID") and os.environ.get("PAYOS_API_KEY")
                and os.environ.get("PAYOS_CHECKSUM_KEY"))


def _get_client():
    global _client
    if _client is None:
        _client = PayOS(client_id=os.environ["PAYOS_CLIENT_ID"], api_key=os.environ["PAYOS_API_KEY"],
                        checksum_key=os.environ["PAYOS_CHECKSUM_KEY"])
    return _client


def new_order_code():
    """payOS cần mã đơn là số nguyên dương, không trùng giữa các lần tạo link."""
    return int(time.time() * 1000)


def create_payment_link(order, return_url, cancel_url):
    """Tạo link thanh toán cho đơn. Trả về (payos_order_code, checkout_url). Ném lỗi nếu payOS từ chối."""
    code = new_order_code()
    payment_request = CreatePaymentLinkRequest(
        order_code=code,
        amount=int(order.total_amount),
        description=f"TT {order.code}"[:25],  # payOS giới hạn 25 ký tự cho phần nội dung
        return_url=return_url,
        cancel_url=cancel_url,
    )
    resp = _get_client().payment_requests.create(payment_request)  # truyền theo vị trí, đúng như tài liệu SDK Python
    return code, resp.checkout_url


def get_payment_status(payos_order_code):
    """Hỏi payOS trạng thái link: 'PAID' / 'PENDING' / 'CANCELLED' / 'EXPIRED'... Trả None nếu không hỏi được."""
    try:
        info = _get_client().payment_requests.get(payos_order_code)
        status = getattr(info, "status", None)
        status = getattr(status, "value", status)
        return str(status).upper() if status is not None else None
    except Exception:  # noqa: BLE001
        return None


def verify_webhook(raw_body):
    """Kiểm tra chữ ký webhook payOS. Trả về dữ liệu đã xác thực, ném lỗi nếu chữ ký sai."""
    return _get_client().webhooks.verify(raw_body)
