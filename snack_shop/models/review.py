from datetime import datetime
from extensions import db


class Review(db.Model):
    __tablename__ = "reviews"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    rating = db.Column(db.Integer, nullable=False)  # 1-5 sao
    comment = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Phản hồi của nhân viên / quản lý (hiện công khai dưới đánh giá)
    reply_text = db.Column(db.Text, nullable=True)
    reply_at = db.Column(db.DateTime, nullable=True)
    reply_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    product = db.relationship("Product", backref=db.backref("reviews", cascade="all, delete-orphan"))
    user = db.relationship("User", foreign_keys=[user_id])
    reply_by = db.relationship("User", foreign_keys=[reply_by_id])

    media = db.relationship("ReviewMedia", backref="review", lazy=True, cascade="all, delete-orphan",
                            order_by="ReviewMedia.id")

    # Mỗi khách chỉ được đánh giá 1 sản phẩm 1 lần (gửi lại thì cập nhật, không tạo bản ghi mới)
    __table_args__ = (db.UniqueConstraint("product_id", "user_id", name="uq_product_user_review"),)


class ReviewMedia(db.Model):
    """Ảnh / video khách đính kèm trong đánh giá sản phẩm (file nằm ở uploads/reviews/)."""
    __tablename__ = "review_media"

    id = db.Column(db.Integer, primary_key=True)
    review_id = db.Column(db.Integer, db.ForeignKey("reviews.id"), nullable=False, index=True)
    kind = db.Column(db.String(10), nullable=False)  # image | video
    filename = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
