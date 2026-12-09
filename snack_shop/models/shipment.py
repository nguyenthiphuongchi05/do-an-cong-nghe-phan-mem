from datetime import datetime
from sqlalchemy.orm import backref

from extensions import db


class Shipment(db.Model):
    """Vận đơn của một đơn hàng online (mã vận đơn, tài xế, trạng thái giao hàng, điểm khách chấm cho tài xế)."""
    __tablename__ = "shipments"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, unique=True)
    tracking_code = db.Column(db.String(40), unique=True, nullable=False)  # mã vận đơn, ví dụ SNKDH20261106162152
    carrier = db.Column(db.String(60), nullable=False, default="SnackShip Express")

    driver_name = db.Column(db.String(120), nullable=True)
    driver_phone = db.Column(db.String(20), nullable=True)

    # created | picked_up | in_transit | out_for_delivery | delivered | failed | on_hold | returned
    status = db.Column(db.String(20), nullable=False, default="created", index=True)

    driver_rating = db.Column(db.Integer, nullable=True)  # khách chấm 1-5 sao sau khi nhận hàng
    driver_rating_comment = db.Column(db.String(255), nullable=True)
    rated_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    order = db.relationship("Order", backref=backref("shipment", uselist=False, cascade="all, delete-orphan"))
    events = db.relationship("ShipmentEvent", backref="shipment", lazy=True, cascade="all, delete-orphan",
                             order_by="ShipmentEvent.created_at, ShipmentEvent.id")


class ShipmentEvent(db.Model):
    """Một mốc trên hành trình giao hàng (hiện ở dòng thời gian của khách)."""
    __tablename__ = "shipment_events"

    id = db.Column(db.Integer, primary_key=True)
    shipment_id = db.Column(db.Integer, db.ForeignKey("shipments.id"), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False)
    note = db.Column(db.String(255), nullable=True)  # ghi chú của nhân viên, ví dụ "Đã đến trạm Cầu Giấy"
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
