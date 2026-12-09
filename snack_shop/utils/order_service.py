"""Nghiệp vụ đơn hàng dùng chung cho nhân viên / quản lý (đổi trạng thái, xử lý yêu cầu đổi-hủy)."""
from datetime import datetime, timedelta

from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError

from extensions import db
from models import Product, OrderStatusLog
from utils.audit import log_event
from utils.branch import default_branch_id
from utils.inventory import add_stock, restore_lots
from utils.helpers import order_status_label, generate_order_code

# Luồng trạng thái hợp lệ: chỉ đi tiến hoặc hủy, đơn đã hoàn thành/đã hủy là trạng thái cuối
ALLOWED_TRANSITIONS = {
    "pending": ["confirmed", "cancelled"],
    "confirmed": ["shipping", "cancelled"],
    "shipping": ["completed", "cancelled"],
    "completed": [],
    "cancelled": [],
}

EXCHANGE_WINDOW_DAYS = 7  # khách được yêu cầu đổi hàng trong 7 ngày kể từ khi đơn hoàn thành
CANCEL_ALLOWED_STATUSES = ("pending", "confirmed")  # khách chỉ được yêu cầu hủy khi đơn chưa giao

REQUEST_TYPE_LABELS = {"cancel": "Hủy đơn", "exchange": "Đổi hàng"}
REQUEST_STATUS_LABELS = {"pending": "Chờ xử lý", "approved": "Đã chấp nhận", "rejected": "Đã từ chối"}


BANK_PAID_REQUIRED = ("shipping", "completed")  # đơn chuyển khoản phải thu tiền trước khi giao / hoàn thành


def awaiting_bank_payment(order):
    """Đơn chuyển khoản ngân hàng mà chưa ghi nhận đã thu tiền."""
    return order.payment_method == "bank_transfer" and not order.is_paid


def mark_order_paid(order, source="payOS"):
    """Ghi nhận đơn đã nhận tiền (dùng cho cổng thanh toán tự báo về). Trả True nếu có thay đổi."""
    if order.is_paid or order.status == "cancelled":
        return False
    order.is_paid = True
    db.session.commit()
    log_event("order_paid", f"Đơn {order.code}: đã nhận tiền qua {source}", category="order", user=None)
    return True


def payment_deadline(order, hours=24):
    """Hạn thanh toán của đơn chuyển khoản (UTC): giờ đặt + hours. None nếu không áp dụng."""
    if order.payment_method != "bank_transfer" or order.is_paid or order.status == "cancelled" or not order.created_at:
        return None
    return order.created_at + timedelta(hours=hours)


def cancel_unpaid_bank_orders(hours=24):
    """Tự hủy các đơn chuyển khoản chưa thanh toán sau `hours` giờ kể từ lúc đặt (hoàn tồn kho). Trả về số đơn đã hủy.

    Trước khi hủy, nếu payOS đang bật thì hỏi payOS: đơn đã PAID (webhook bị lỡ) thì ghi nhận đã thanh toán, không hủy.
    Chỉ đụng tới đơn 'pending' / 'confirmed' (đơn đã giao thì không tự hủy)."""
    from models import Order
    from utils import payos_service
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    orders = Order.query.filter(
        Order.payment_method == "bank_transfer", Order.is_paid.is_(False),
        Order.status.in_(("pending", "confirmed")), Order.created_at < cutoff,
    ).all()
    cancelled = 0
    for order in orders:
        try:
            if payos_service.is_enabled() and order.payos_order_code:
                status = payos_service.get_payment_status(order.payos_order_code)
                if status == "PAID":
                    mark_order_paid(order)
                    continue
                if status is None:
                    continue  # không hỏi được payOS: bỏ qua, lượt quét sau thử lại (tránh hủy nhầm đơn đã trả tiền)
            restock_items(order)
            order.status = "cancelled"
            order.handled_at = datetime.utcnow()
            db.session.add(OrderStatusLog(order_id=order.id, status="cancelled", actor_id=None,
                                          created_at=order.handled_at))
            if order.channel != "counter":
                from utils.shipping import sync_shipment_with_order
                sync_shipment_with_order(order, "cancelled", None)
            db.session.commit()
            log_event("order_auto_cancel",
                      f"Đơn {order.code}: tự động hủy vì chưa thanh toán chuyển khoản sau {hours} giờ",
                      category="order", user=None)
            cancelled += 1
        except Exception:  # noqa: BLE001 - lỗi 1 đơn không được chặn các đơn còn lại
            db.session.rollback()
    return cancelled


def start_unpaid_order_sweeper(app):
    """Chạy nền: mỗi UNPAID_SWEEP_MINUTES phút quét và hủy đơn chuyển khoản quá hạn thanh toán."""
    import threading
    import time

    def loop():
        time.sleep(5)
        while True:
            try:
                with app.app_context():
                    n = cancel_unpaid_bank_orders(app.config["UNPAID_CANCEL_HOURS"])
                    if n:
                        app.logger.info("Đã tự hủy %s đơn chuyển khoản quá hạn thanh toán", n)
            except Exception:  # noqa: BLE001
                app.logger.exception("Lỗi khi quét đơn quá hạn thanh toán")
            time.sleep(max(1, app.config["UNPAID_SWEEP_MINUTES"]) * 60)

    threading.Thread(target=loop, name="unpaid-order-sweeper", daemon=True).start()


def add_order_with_unique_code(order, max_attempts=10):
    """Lưu đơn (add + flush) với mã đơn không trùng.

    Mã đơn tính theo giây nên 2 đơn cùng giây sẽ trùng; cột `code` là UNIQUE nên lần lưu thứ hai
    sẽ lỗi. Ở đây thử lại với hậu tố 01, 02, ... trong một SAVEPOINT (không ảnh hưởng phần còn lại
    của giao dịch). Gọi hàm này thay cho db.session.add(order) + flush() khi tạo đơn mới."""
    base = generate_order_code()
    last_error = None
    for n in range(max_attempts):
        order.code = base if n == 0 else f"{base}{n:02d}"
        try:
            with db.session.begin_nested():
                db.session.add(order)
                db.session.flush()
            return order
        except IntegrityError as exc:
            last_error = exc
    raise last_error


DELIVERY_DAYS = 2  # ngày giao dự kiến = ngày cửa hàng xác nhận đơn + 2 ngày (ước tính cố định cho đồ án)


def order_timeline(order):
    """Dòng thời gian theo dõi đơn kiểu Shopee (mới nhất ở trên).

    - "Đã đặt": created_at. "Đã xác nhận" / "Đã hủy": bảng order_status_logs.
    - Sau khi giao cho vận chuyển: các mốc của vận đơn (shipment_events): chờ lấy, đã lấy, trung chuyển, đang giao,
      giao thành công / thất bại / lưu kho / hoàn hàng.
    - Đơn cũ không có log / vận đơn: dùng handled_at, completed_at cho trạng thái hiện tại."""
    from utils.shipping import ship_label, hub_for_order
    branch = order.branch.name if order.branch else "cửa hàng"
    shipment = order.shipment
    driver = (shipment.driver_name if shipment and shipment.driver_name else "của trạm")

    order_texts = {
        "pending": ("Đơn hàng đã được đặt", "Đang chờ cửa hàng xác nhận."),
        "confirmed": ("Cửa hàng đã xác nhận đơn", f"{branch} đang chuẩn bị hàng."),
        "shipping": ("Đơn hàng đang trên đường giao", f"Rời {branch}, giao đến: {order.shipping_address}."),
        "completed": ("Giao hàng thành công", "Cảm ơn bạn đã mua hàng tại SnackShop."),
        "cancelled": ("Đơn hàng đã bị hủy", "Tồn kho đã được hoàn lại."),
    }
    hub = hub_for_order(order)
    ship_texts = {
        "created": ("Chờ đơn vị vận chuyển lấy hàng", f"{branch} đã chuẩn bị xong hàng, bàn giao cho SnackShip Express."),
        "picked_up": ("Đơn vị vận chuyển đã lấy hàng", f"SnackShip Express đã lấy hàng tại {branch}."),
        "in_transit": ("Đơn hàng đã đến trạm trung chuyển", f"Đơn hàng đã đến {hub}."),
        "out_for_delivery": ("Đơn hàng đang được giao đến bạn", f"Shipper {driver} ({hub}) đang trên đường, vui lòng chú ý điện thoại."),
        "delivered": ("Giao hàng thành công", "Cảm ơn bạn đã mua hàng tại SnackShop."),
        "failed": ("Giao hàng không thành công", "Shipper chưa giao được cho bạn."),
        "on_hold": ("Đơn hàng được lưu kho", f"Đơn lưu tại {hub}, sẽ được giao lại, vui lòng giữ liên lạc."),
        "returned": ("Đơn hàng được hoàn về cửa hàng", "Giao hàng không thành công nhiều lần."),
    }

    events = [(order.created_at, order_texts["pending"][0], order_texts["pending"][1])]
    seen = {"pending"}
    for log in order.status_logs:
        seen.add(log.status)
        if shipment and log.status in ("shipping", "completed"):
            continue  # đã có mốc chi tiết từ vận đơn
        events.append((log.created_at, *order_texts[log.status]))
    if shipment:
        for ev in shipment.events:
            title, detail = ship_texts[ev.status]
            events.append((ev.created_at, title, ev.note or detail))
    if order.status not in seen and not (shipment and order.status in ("shipping", "completed")):
        when = order.completed_at if order.status == "completed" else None
        events.append((when or order.handled_at or order.created_at, *order_texts[order.status]))
    events.sort(key=lambda e: e[0] or order.created_at)
    return [{"time": t, "title": title, "detail": detail} for t, title, detail in reversed(events)]


def expected_delivery_date(order):
    """Ngày giao dự kiến = ngày cửa hàng xác nhận + DELIVERY_DAYS. Trả None nếu đơn chưa được xác nhận,
    đã kết thúc, bán tại quầy, hoặc ngày dự kiến đã qua (khi đó giao diện chỉ báo trạng thái, không hiện ngày cũ)."""
    if order.channel == "counter" or order.status not in ("confirmed", "shipping"):
        return None
    confirmed_at = next((log.created_at for log in order.status_logs if log.status == "confirmed"), None)
    confirmed_at = confirmed_at or order.handled_at
    if not confirmed_at:
        return None
    eta = confirmed_at + timedelta(days=DELIVERY_DAYS)
    return eta if eta >= datetime.utcnow() else None


def restock_items(order):
    """Hoàn tồn kho các dòng của đơn về ĐÚNG chi nhánh đã bán, bằng UPDATE nguyên tử (không đọc-rồi-ghi)
    để không ghi đè lên lượt bán / nhập diễn ra cùng lúc."""
    branch_id = order.branch_id or default_branch_id()
    for item in order.items:
        if item.product_id:
            add_stock(item.product_id, branch_id, item.quantity)
            restore_lots("order_item", item.id)  # hoàn đúng lô (và hạn dùng) đã xuất lúc bán


REFUND_STATUS_LABELS = {"pending": "Chờ hoàn tiền", "done": "Đã hoàn tiền"}


def open_refund_if_needed(order):
    """Đơn chuyển khoản ĐÃ thu tiền mà bị hủy -> chuyển sang 'Chờ hoàn tiền' để nhân viên chuyển khoản lại cho khách."""
    if order.payment_method == "bank_transfer" and order.is_paid and not order.refund_status:
        order.refund_status = "pending"
        order.refund_amount = order.total_amount
        order.refund_requested_at = datetime.utcnow()
        log_event("order_refund_pending", f"Đơn {order.code}: hủy đơn đã thu {order.total_amount:,}đ, chờ hoàn tiền cho khách",
                  category="order", user=None)
        return True
    return False


def complete_refund(order, note, actor):
    """Nhân viên đã chuyển khoản lại cho khách. Bắt buộc ghi mã giao dịch hoặc ghi chú. Trả về (ok, message)."""
    if order.refund_status != "pending":
        return False, "Đơn này không ở trạng thái chờ hoàn tiền."
    note = (note or "").strip()
    if len(note) < 3:
        return False, "Hãy nhập mã giao dịch hoàn tiền hoặc ghi chú (ít nhất 3 ký tự)."
    order.refund_status = "done"
    order.refund_note = note[:255]
    order.refund_at = datetime.utcnow()
    order.refund_by_id = actor.id
    db.session.commit()
    log_event("order_refund_done", f"Đơn {order.code}: đã hoàn {order.refund_amount:,}đ cho khách ({order.refund_note})",
              category="order", user=actor)
    return True, f"Đã ghi nhận hoàn tiền cho đơn {order.code}."


def change_order_status(order, new_status, actor, via_shipment=False):
    """Đổi trạng thái đơn theo luồng hợp lệ. Trả về (ok, message).
    - Hủy đơn: hoàn lại tồn kho đã trừ lúc đặt.
    - Hoàn thành: đơn COD được coi là đã thu tiền.
    - Ghi lại nhân viên xử lý để thống kê hiệu suất.
    """
    if new_status == order.status:
        return False, "Đơn hàng đã ở trạng thái này."
    if new_status not in ALLOWED_TRANSITIONS.get(order.status, []):
        return False, (
            f"Không thể chuyển đơn từ '{order_status_label(order.status)}' "
            f"sang '{order_status_label(new_status)}'."
        )

    if new_status == "completed" and order.channel != "counter" and not via_shipment:
        return False, ("Đơn online chỉ hoàn thành khi vận đơn được xác nhận \"Giao thành công\". "
                       "Hãy cập nhật từng chặng ở khung Vận chuyển: đã lấy hàng → trung chuyển → đang giao → giao thành công.")

    if new_status in BANK_PAID_REQUIRED and awaiting_bank_payment(order):
        return False, (f"Đơn {order.code} thanh toán chuyển khoản nhưng chưa thu được tiền, chưa thể "
                       f"{'giao hàng' if new_status == 'shipping' else 'hoàn thành'}. "
                       "Hãy kiểm tra sao kê rồi bấm \"Đánh dấu đã nhận tiền\" trong Chi tiết đơn.")

    old_status = order.status
    if new_status == "cancelled":
        restock_items(order)
        open_refund_if_needed(order)
    if new_status == "completed":
        order.completed_at = datetime.utcnow()
        if order.payment_method == "cod":
            order.is_paid = True

    order.status = new_status
    order.handled_by_id = actor.id
    order.handled_at = datetime.utcnow()
    db.session.add(OrderStatusLog(order_id=order.id, status=new_status, actor_id=actor.id,
                                  created_at=order.handled_at))  # lưu lịch sử cho dòng thời gian
    if order.channel != "counter":
        from utils.shipping import sync_shipment_with_order
        sync_shipment_with_order(order, new_status, actor)  # giữ vận đơn khớp với đơn
    db.session.commit()

    log_event(
        "order_status",
        f"Đơn {order.code}: {order_status_label(old_status)} → {order_status_label(new_status)}",
        category="order", user=actor,
    )
    return True, f"Đã cập nhật đơn {order.code}: {order_status_label(new_status)}."


def can_request(order, request_type):
    """Kiểm tra khách có được gửi yêu cầu đổi/hủy cho đơn này không. Trả về (ok, lý_do_nếu_không)."""
    if order.request_status == "pending":
        return False, "Đơn hàng này đang có một yêu cầu chờ xử lý."
    if request_type == "cancel":
        if order.status not in CANCEL_ALLOWED_STATUSES:
            return False, "Chỉ có thể yêu cầu hủy khi đơn chưa được giao đi."
        return True, ""
    if request_type == "exchange":
        if order.status != "completed":
            return False, "Chỉ có thể yêu cầu đổi hàng sau khi đơn đã hoàn thành."
        done_at = order.completed_at or order.created_at
        if datetime.utcnow() - done_at > timedelta(days=EXCHANGE_WINDOW_DAYS):
            return False, f"Đã quá {EXCHANGE_WINDOW_DAYS} ngày kể từ khi nhận hàng, không thể yêu cầu đổi."
        return True, ""
    return False, "Loại yêu cầu không hợp lệ."


def resolve_request(order, approve, note, actor):
    """Nhân viên chấp nhận / từ chối yêu cầu. Trả về (ok, message)."""
    if order.request_status != "pending":
        return False, "Đơn này không có yêu cầu nào đang chờ xử lý."

    if approve and order.request_type == "cancel":
        ok, message = change_order_status(order, "cancelled", actor)
        if not ok:
            return False, message

    order.request_status = "approved" if approve else "rejected"
    order.request_note = (note or "").strip()[:255] or None
    order.request_handled_by_id = actor.id
    db.session.commit()

    log_event(
        "order_request",
        f"{'Chấp nhận' if approve else 'Từ chối'} yêu cầu {REQUEST_TYPE_LABELS.get(order.request_type, '')} "
        f"của đơn {order.code}",
        category="order", user=actor,
    )
    return True, "Đã xử lý yêu cầu."
