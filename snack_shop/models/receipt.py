from datetime import datetime
from extensions import db

RECEIPT_STATUSES = ["pending", "completed", "cancelled"]

RECEIPT_STATUS_META = {
    "pending": {"label": "Chờ nhập hàng", "class": "bg-warning text-dark"},
    "completed": {"label": "Đã nhập kho", "class": "bg-success"},
    "cancelled": {"label": "Đã hủy", "class": "bg-secondary"},
}


class PhieuNhap(db.Model):
    """Phiếu nhập hàng: quản lý lập phiếu + phân công nhân viên, nhân viên ghi nhận số lượng
    thực nhận -> khi hoàn tất, tồn kho sản phẩm được cộng tương ứng."""
    __tablename__ = "phieu_nhap"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)  # ví dụ PN20261015001
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False)

    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)  # quản lý lập phiếu
    assigned_to_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)  # nhân viên được phân công
    received_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)  # người ghi nhận nhập thực tế

    branch_id = db.Column(db.Integer, db.ForeignKey("chi_nhanh.id"), nullable=True, index=True)  # chi nhánh nhận hàng
    status = db.Column(db.String(20), nullable=False, default="pending")
    note = db.Column(db.String(500))
    total_amount = db.Column(db.Integer, nullable=False, default=0)  # tổng giá trị thực nhập (tính khi hoàn tất)
    kind = db.Column(db.String(20), nullable=False, default="purchase")  # purchase: nhập từ nhà cung cấp · transfer: nhận chuyển kho (mang theo hạn dùng)
    transfer_id = db.Column(db.Integer, nullable=True)  # phiếu chuyển kho tương ứng (kind = transfer)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    received_at = db.Column(db.DateTime, nullable=True)

    supplier = db.relationship("Supplier")
    branch = db.relationship("ChiNhanh", foreign_keys=[branch_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    assigned_to = db.relationship("User", foreign_keys=[assigned_to_id])
    received_by = db.relationship("User", foreign_keys=[received_by_id])
    items = db.relationship(
        "ChiTietPhieuNhap", backref="receipt", lazy=True, cascade="all, delete-orphan",
        order_by="ChiTietPhieuNhap.id",
    )

    @property
    def status_label(self):
        return RECEIPT_STATUS_META.get(self.status, {}).get("label", self.status)

    @property
    def status_class(self):
        return RECEIPT_STATUS_META.get(self.status, {}).get("class", "bg-secondary")

    @property
    def expected_amount(self):
        """Giá trị dự kiến theo số lượng đặt."""
        return sum(i.quantity * i.import_price for i in self.items)

    def __repr__(self):
        return f"<PhieuNhap {self.code}>"


class ChiTietPhieuNhap(db.Model):
    """Từng dòng hàng trong phiếu nhập."""
    __tablename__ = "chi_tiet_phieu_nhap"

    id = db.Column(db.Integer, primary_key=True)
    receipt_id = db.Column(db.Integer, db.ForeignKey("phieu_nhap.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)

    quantity = db.Column(db.Integer, nullable=False)  # số lượng dự kiến nhập
    received_quantity = db.Column(db.Integer, nullable=True)  # số lượng thực nhận (nhân viên ghi nhận)
    import_price = db.Column(db.Integer, nullable=False, default=0)  # giá nhập / đơn vị (VNĐ)
    expiry_date = db.Column(db.Date, nullable=True)  # hạn sử dụng của lô hàng
    remaining_quantity = db.Column(db.Integer, nullable=True)  # số lượng còn lại của lô (None = lô cũ, chưa theo dõi)

    product = db.relationship("Product")

    @property
    def subtotal(self):
        """Thành tiền: theo số lượng thực nhận nếu đã ghi nhận, ngược lại theo số lượng dự kiến."""
        qty = self.received_quantity if self.received_quantity is not None else self.quantity
        return qty * self.import_price


class PhieuTraNCC(db.Model):
    """Phiếu trả hàng hết hạn cho nhà cung cấp (chỉ lập khi lô quá hạn còn nhiều)."""
    __tablename__ = "phieu_tra_ncc"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)  # ví dụ TH20261119-12
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False)
    branch_id = db.Column(db.Integer, db.ForeignKey("chi_nhanh.id"), nullable=True, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    lot_id = db.Column(db.Integer, db.ForeignKey("chi_tiet_phieu_nhap.id"), nullable=False, unique=True)  # mỗi lô trả một lần
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Integer, nullable=False, default=0)  # giá nhập của lô
    amount = db.Column(db.Integer, nullable=False, default=0)  # giá trị hàng trả = số lượng x giá nhập
    reason = db.Column(db.String(255))
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    supplier = db.relationship("Supplier")
    product = db.relationship("Product")
    branch = db.relationship("ChiNhanh", foreign_keys=[branch_id])
    lot = db.relationship("ChiTietPhieuNhap")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class LoXuat(db.Model):
    """Ghi lại hàng xuất ra từ lô nào, bao nhiêu (bán cho đơn hàng, gửi đi chuyển kho).
    Dùng để hoàn đúng lô khi hủy đơn / thu hồi chuyển kho, và để chuyển hạn dùng sang chi nhánh nhận."""
    __tablename__ = "lo_xuat"

    id = db.Column(db.Integer, primary_key=True)
    ref_type = db.Column(db.String(20), nullable=False)  # order_item | transfer_item
    ref_id = db.Column(db.Integer, nullable=False)
    lot_id = db.Column(db.Integer, db.ForeignKey("chi_tiet_phieu_nhap.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    supplier_id = db.Column(db.Integer, nullable=True)  # chụp lại thông tin lô để chi nhánh nhận không cần đọc lô của chi nhánh gửi
    import_price = db.Column(db.Integer, nullable=False, default=0)
    expiry_date = db.Column(db.Date, nullable=True)

    __table_args__ = (db.Index("ix_lo_xuat_ref", "ref_type", "ref_id"),)
