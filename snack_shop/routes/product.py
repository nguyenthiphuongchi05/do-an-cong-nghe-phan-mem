from datetime import datetime

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, abort, current_app
from flask_login import login_required, current_user

from extensions import db
from models import Product, Category, Order, OrderItem, Review, ReviewMedia, Wishlist
from utils.audit import log_event
from utils.decorators import permission_required
from utils.profanity import find_profanity
from utils.upload import save_review_media, delete_review_media

product_bp = Blueprint("product", __name__, url_prefix="/san-pham")


def _get_wishlist_ids(user_id):
    return {
        w.product_id for w in Wishlist.query.filter_by(user_id=user_id).all()
    }


@product_bp.route("/")
def list_products():
    page = request.args.get("page", 1, type=int)
    category_slug = request.args.get("danh-muc")
    keyword = request.args.get("q", "").strip()

    query = Product.query

    if category_slug:
        category = Category.query.filter_by(slug=category_slug).first()
        if category:
            query = query.filter_by(category_id=category.id)

    if keyword:
        query = query.filter(Product.name.ilike(f"%{keyword}%"))

    pagination = query.order_by(Product.created_at.desc()).paginate(page=page, per_page=12, error_out=False)
    categories = Category.query.all()

    wishlist_ids = _get_wishlist_ids(current_user.id) if current_user.is_authenticated else set()

    return render_template(
        "product/list.html",
        products=pagination.items,
        pagination=pagination,
        categories=categories,
        current_category=category_slug,
        keyword=keyword,
        wishlist_ids=wishlist_ids,
    )


@product_bp.route("/goi-y")
def suggest():
    """Gợi ý sản phẩm dùng cho ô tìm kiếm tự động (autocomplete), trả về JSON."""
    keyword = request.args.get("q", "").strip()
    if len(keyword) < 2:
        return jsonify([])

    results = Product.query.filter(Product.name.ilike(f"%{keyword}%")).limit(8).all()
    return jsonify([
        {"name": p.name, "slug": p.slug, "price": p.final_price, "image": p.image_url}
        for p in results
    ])


@product_bp.route("/<slug>")
def detail(slug):
    product = Product.query.filter_by(slug=slug).first_or_404()
    related_products = (
        Product.query.filter_by(category_id=product.category_id)
        .filter(Product.id != product.id)
        .limit(4)
        .all()
    )

    reviews = (
        Review.query.filter_by(product_id=product.id)
        .order_by(Review.created_at.desc())
        .all()
    )

    user_review = None
    can_review = False
    is_wishlisted = False
    if current_user.is_authenticated:
        user_review = Review.query.filter_by(product_id=product.id, user_id=current_user.id).first()
        can_review = (
            db.session.query(OrderItem.id)
            .join(Order, Order.id == OrderItem.order_id)
            .filter(Order.user_id == current_user.id, OrderItem.product_id == product.id, Order.status == "completed")
            .first()
            is not None
        )
        is_wishlisted = Wishlist.query.filter_by(user_id=current_user.id, product_id=product.id).first() is not None

    return render_template(
        "product/detail.html",
        product=product,
        related_products=related_products,
        reviews=reviews,
        user_review=user_review,
        can_review=can_review,
        is_wishlisted=is_wishlisted,
    )


def _has_received(user_id, product_id):
    """Khách đã NHẬN hàng (đơn hoàn thành) có sản phẩm này."""
    return (db.session.query(OrderItem.id)
            .join(Order, Order.id == OrderItem.order_id)
            .filter(Order.user_id == user_id, OrderItem.product_id == product_id, Order.status == "completed")
            .first() is not None)


@product_bp.route("/<slug>/danh-gia", methods=["POST"])
@login_required
def add_review(slug):
    """Khách đã nhận hàng viết đánh giá: số sao, bình luận, tối đa 5 ảnh và 1 video."""
    product = Product.query.filter_by(slug=slug).first_or_404()
    back = url_for("product.detail", slug=slug) + "#review"
    rating = request.form.get("rating", type=int)
    comment = request.form.get("comment", "").strip()[:1000]
    cfg = current_app.config

    if not rating or rating < 1 or rating > 5:
        flash("Vui lòng chọn số sao từ 1 đến 5.", "danger")
        return redirect(back)
    bad_words = find_profanity(comment)
    if bad_words:
        flash("Đánh giá chứa từ ngữ thô tục / xúc phạm nên không được đăng. Vui lòng chỉnh sửa nội dung.", "danger")
        return redirect(back)
    if not _has_received(current_user.id, product.id):
        flash("Bạn cần nhận được sản phẩm này (đơn hàng đã hoàn thành) trước khi đánh giá.", "warning")
        return redirect(back)

    existing = Review.query.filter_by(product_id=product.id, user_id=current_user.id).first()
    remove_ids = set(request.form.getlist("remove_media", type=int))
    kept = [m for m in (existing.media if existing else []) if m.id not in remove_ids]
    new_images = [f for f in request.files.getlist("images") if f and f.filename]
    new_video = request.files.get("video")
    new_video = new_video if new_video and new_video.filename else None

    kept_images = [m for m in kept if m.kind == "image"]
    if len(kept_images) + len(new_images) > cfg["REVIEW_MAX_IMAGES"]:
        flash(f"Mỗi đánh giá tối đa {cfg['REVIEW_MAX_IMAGES']} ảnh.", "danger")
        return redirect(back)

    saved = []  # (kind, filename) vừa lưu; nếu có lỗi thì xóa lại hết
    try:
        for f in new_images:
            saved.append(("image", save_review_media(f, "image")))
        if new_video:
            saved.append(("video", save_review_media(new_video, "video")))
    except ValueError as exc:
        for _, name in saved:
            delete_review_media(name)
        flash(str(exc), "danger")
        return redirect(back)

    to_delete_files = []
    if existing:
        existing.rating = rating
        existing.comment = comment
        existing.created_at = datetime.utcnow()
        review = existing
        for m in list(existing.media):
            # bị tích xóa, hoặc có video mới thay video cũ
            if m.id in remove_ids or (new_video and m.kind == "video"):
                to_delete_files.append(m.filename)
                existing.media.remove(m)
        flash("Đã cập nhật đánh giá của bạn.", "success")
    else:
        review = Review(product_id=product.id, user_id=current_user.id, rating=rating, comment=comment)
        db.session.add(review)
        flash("Cảm ơn bạn đã đánh giá sản phẩm!", "success")
    for kind, name in saved:
        review.media.append(ReviewMedia(kind=kind, filename=name))
    db.session.commit()
    for name in to_delete_files:
        delete_review_media(name)
    return redirect(back)


@product_bp.route("/danh-gia/<int:review_id>/phan-hoi", methods=["POST"])
@login_required
@permission_required("order.process", "product.manage")
def reply_review(review_id):
    """Nhân viên / quản lý trả lời đánh giá (gửi nội dung rỗng = gỡ phản hồi)."""
    review = db.session.get(Review, review_id)
    if not review:
        abort(404)
    from routes.admin import _safe_next
    back = _safe_next(request.form.get("next")) or (url_for("product.detail", slug=review.product.slug) + "#review")
    text = request.form.get("reply", "").strip()[:1000]
    if not text:
        if review.reply_text:
            review.reply_text = review.reply_at = review.reply_by_id = None
            db.session.commit()
            log_event("review_reply_remove", f"Gỡ phản hồi đánh giá #{review.id}", category="product")
            flash("Đã gỡ phản hồi.", "success")
        else:
            flash("Vui lòng nhập nội dung phản hồi.", "warning")
        return redirect(back)
    bad_words = find_profanity(text)
    if bad_words:
        flash("Phản hồi chứa từ ngữ thô tục / xúc phạm nên không được đăng. Vui lòng chỉnh sửa.", "danger")
        return redirect(back)
    review.reply_text = text
    review.reply_at = datetime.utcnow()
    review.reply_by_id = current_user.id
    db.session.commit()
    log_event("review_reply", f"Phản hồi đánh giá #{review.id} của {review.user.email} (sản phẩm {review.product.slug})", category="product")
    flash("Đã đăng phản hồi.", "success")
    return redirect(back)


@product_bp.route("/danh-gia/<int:review_id>/xoa", methods=["POST"])
@login_required
@permission_required("order.process", "product.manage")
def delete_review(review_id):
    """Nhân sự gỡ đánh giá vi phạm (spam, ảnh / video không phù hợp)."""
    review = db.session.get(Review, review_id)
    if not review:
        abort(404)
    slug = review.product.slug
    files = [m.filename for m in review.media]
    log_event("review_delete", f"Gỡ đánh giá #{review.id} của {review.user.email} (sản phẩm {slug})", category="product", level="warning")
    db.session.delete(review)
    db.session.commit()
    for name in files:
        delete_review_media(name)
    flash("Đã gỡ đánh giá.", "success")
    return redirect(url_for("product.detail", slug=slug) + "#review")
