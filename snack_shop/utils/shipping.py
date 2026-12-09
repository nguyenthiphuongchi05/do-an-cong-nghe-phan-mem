"""Vận đơn / giao hàng kiểu Shopee: mã vận đơn, tài xế, các chặng giao hàng.

Vòng đời vận đơn (đi cùng trạng thái đơn hàng "Đang giao"; đơn vị vận chuyển lấy hàng -> trạm trung chuyển khu vực -> shipper của trạm giao):
  Chờ lấy hàng -> Đã lấy hàng -> (Đang trung chuyển) -> Đang giao hàng -> Giao thành công
                                                         └> Phát thất bại -> Lưu kho / giao lại -> Đang giao hàng ...
                                                                          └> Hoàn hàng
Giao thành công => đơn "Hoàn thành". Hoàn hàng => đơn "Đã hủy" (hoàn lại tồn kho).
"""
from datetime import datetime

from extensions import db
from models import Shipment, ShipmentEvent

SHIP_LABELS = {
    "created": "Chờ lấy hàng",
    "picked_up": "Đã lấy hàng",
    "in_transit": "Đang trung chuyển",
    "out_for_delivery": "Đang giao hàng",
    "delivered": "Giao thành công",
    "failed": "Phát thất bại",
    "on_hold": "Lưu kho / chờ giao lại",
    "returned": "Hoàn hàng",
}

SHIP_TRANSITIONS = {
    "created": ["picked_up"],
    "picked_up": ["in_transit"],  # bắt buộc qua trạm trung chuyển
    "in_transit": ["out_for_delivery"],
    "out_for_delivery": ["delivered", "failed"],
    "failed": ["on_hold", "returned"],
    "on_hold": ["out_for_delivery", "returned"],
    "delivered": [],
    "returned": [],
}

FINAL_STATUSES = ("delivered", "returned")


def ship_label(status):
    return SHIP_LABELS.get(status, status)


# ---------- Trạm trung chuyển theo khu vực (mô phỏng đơn vị vận chuyển kiểu Shopee) ----------
# Địa chỉ giao có từ khóa (không dấu) nào thì đơn đi qua trạm trung chuyển của khu vực đó.
HUBS = [
    (("ha noi", "hanoi"), "Trạm trung chuyển Hà Nội"),
    (("ho chi minh", "hcm", "sai gon", "saigon"), "Trạm trung chuyển TP.HCM"),
    (("nam dinh",), "Trạm trung chuyển Nam Định"),
    (("da nang",), "Trạm trung chuyển Đà Nẵng"),
    (("hai phong",), "Trạm trung chuyển Hải Phòng"),
    (("can tho",), "Trạm trung chuyển Cần Thơ"),
]
DEFAULT_HUB = "Trạm trung chuyển khu vực giao hàng"

# Shipper mô phỏng của đơn vị vận chuyển (khách chỉ thấy tên + SĐT, web không có tài khoản shipper)
DEMO_DRIVERS = [
    ("Nguyễn Văn Hùng", "0912000101"), ("Trần Minh Tuấn", "0912000102"), ("Lê Quang Huy", "0912000103"),
    ("Phạm Đức Thành", "0912000104"), ("Hoàng Văn Nam", "0912000105"), ("Vũ Thanh Sơn", "0912000106"),
]


def _plain(text):
    import unicodedata
    text = unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def hub_for_order(order):
    """Trạm trung chuyển phụ trách khu vực của địa chỉ giao hàng."""
    addr = _plain(order.shipping_address)
    for keys, name in HUBS:
        if any(k in addr for k in keys):
            return name
    return DEFAULT_HUB


def pick_driver(order):
    """Shipper của trạm nhận đơn (mô phỏng: chọn cố định theo mã đơn)."""
    return DEMO_DRIVERS[sum(ord(c) for c in order.code) % len(DEMO_DRIVERS)]



def make_tracking_code(order):
    return f"SNK{order.code}"


def ensure_shipment(order, actor=None, driver_name=None, driver_phone=None):
    """Tạo vận đơn cho đơn (nếu chưa có). Không commit: người gọi commit."""
    if order.shipment:
        if driver_name:
            order.shipment.driver_name = driver_name.strip()[:120]
            order.shipment.driver_phone = (driver_phone or "").strip()[:20] or None
        return order.shipment
    shipment = Shipment(
        order_id=order.id, tracking_code=make_tracking_code(order),
        driver_name=(driver_name or "").strip()[:120] or None,
        driver_phone=(driver_phone or "").strip()[:20] or None,
        status="created",
    )
    shipment.events.append(ShipmentEvent(status="created", actor_id=getattr(actor, "id", None)))
    db.session.add(shipment)
    order.shipment = shipment
    return shipment


def _add_event(shipment, status, actor, note=None):
    shipment.status = status
    shipment.events.append(ShipmentEvent(status=status, note=(note or "").strip()[:255] or None,
                                         actor_id=getattr(actor, "id", None), created_at=datetime.utcnow()))


def sync_shipment_with_order(order, new_status, actor):
    """Gọi khi trạng thái ĐƠN đổi (từ change_order_status): giữ vận đơn khớp với đơn. Không commit."""
    if new_status == "shipping":
        ensure_shipment(order, actor)
    elif new_status == "completed" and order.shipment and order.shipment.status != "delivered":
        _add_event(order.shipment, "delivered", actor)
    elif new_status == "cancelled" and order.shipment and order.shipment.status not in FINAL_STATUSES:
        order.shipment.status = "returned"  # đơn hủy: không thêm mốc, dòng thời gian đã có mốc "Đơn hàng đã bị hủy"


def advance_shipment(order, new_status, actor, note=""):
    """Nhân viên chuyển vận đơn sang chặng mới. Trả về (ok, thông báo)."""
    from utils.order_service import change_order_status  # tránh import vòng

    shipment = order.shipment
    if order.status != "shipping" or not shipment:
        return False, "Chỉ cập nhật vận đơn khi đơn đang ở trạng thái 'Đang giao'."
    if new_status not in SHIP_TRANSITIONS.get(shipment.status, []):
        return False, f"Không thể chuyển vận đơn từ '{ship_label(shipment.status)}' sang '{ship_label(new_status)}'."

    note = (note or "").strip()
    hub = hub_for_order(order)
    if new_status == "out_for_delivery" and not shipment.driver_name:
        shipment.driver_name, shipment.driver_phone = pick_driver(order)  # shipper gần khu vực nhận đơn tại trạm
    if not note:
        branch = order.branch.name if order.branch else "cửa hàng"
        note = {
            "picked_up": f"SnackShip Express đã lấy hàng tại {branch}.",
            "in_transit": f"Đơn hàng đã đến {hub}.",
            "out_for_delivery": f"Shipper {shipment.driver_name} ({hub}) đang giao đến bạn.",
        }.get(new_status, "")
    _add_event(shipment, new_status, actor, note)
    if new_status == "delivered":
        ok, message = change_order_status(order, "completed", actor, via_shipment=True)  # commit trong đó
        return ok, message if not ok else f"Đã giao thành công đơn {order.code}."
    if new_status == "returned":
        ok, message = change_order_status(order, "cancelled", actor)
        return ok, message if not ok else f"Đơn {order.code} đã hoàn hàng và được hủy, tồn kho đã hoàn lại."
    db.session.commit()
    return True, f"Vận đơn {shipment.tracking_code}: {ship_label(new_status)}."


def rate_driver(order, user, stars, comment=""):
    """Khách chấm điểm tài xế (1 lần, sau khi đơn đã giao). Trả về (ok, thông báo)."""
    shipment = order.shipment
    if not shipment or shipment.status != "delivered":
        return False, "Chỉ chấm điểm tài xế sau khi đơn đã giao thành công."
    if order.user_id != user.id:
        return False, "Bạn không có quyền đánh giá đơn này."
    if shipment.driver_rating:
        return False, "Bạn đã chấm điểm tài xế cho đơn này rồi."
    try:
        stars = int(stars)
    except (TypeError, ValueError):
        stars = 0
    if not 1 <= stars <= 5:
        return False, "Số sao phải từ 1 đến 5."
    shipment.driver_rating = stars
    shipment.driver_rating_comment = (comment or "").strip()[:255] or None
    shipment.rated_at = datetime.utcnow()
    db.session.commit()
    return True, "Cảm ơn bạn đã chấm điểm tài xế!"
