"""Test bổ sung cho các ca Unit/Integration còn "Untested" trong bộ test case SnackShop (Nhóm 22).
Tên test có mã ca (ut_auth_04, it_cart_04, ...) để ghi vào cột Ghi chú của file Excel.
Chạy:  pytest snack_shop/tests/test_extra.py -q -p no:warnings
"""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from flask import g, has_app_context
from flask.testing import FlaskClient
from wtforms.validators import ValidationError

from app import create_app
from config import Config
from extensions import db
from models import (CartItem, Category, ChiNhanh, Order, OrderItem, OrderVoucher, Product, Review, SavedVoucher,
                    Shipment, User, Voucher)
from utils.branch import default_branch_id
from utils.helpers import generate_receipt_code, is_valid_vn_phone
from utils.order_service import can_request
from utils.timeutil import vn_now
from forms.auth_form import RegisterForm, gmail_only
from utils.password_policy import password_error, POLICY_TEXT

PW = "pw123456"


class FreshUserClient(FlaskClient):
    """Xóa cache người dùng của Flask-Login trước mỗi request (giống test_roles.py)."""
    def open(self, *args, **kwargs):
        if has_app_context():
            g.pop("_login_user", None)
        return super().open(*args, **kwargs)


@pytest.fixture
def app(tmp_path):
    class Cfg(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        WTF_CSRF_ENABLED = False
        BACKUP_FOLDER = str(tmp_path / "backups")
        SYSTEM_UPLOAD_FOLDER = str(tmp_path / "sys")
    app = create_app(Cfg)
    app.test_client_class = FreshUserClient
    with app.app_context():
        yield app


def mk_user(email="khach@t.vn", name="Khach"):
    u = User(full_name=name, email=email, phone="0912345678", role="customer")
    u.set_password(PW)
    db.session.add(u)
    db.session.commit()
    return u


def mk_product(name="Bim bim", slug="bim-bim", price=20000, stock=5):
    cat = Category.query.filter_by(slug="snack").first() or Category(name="Snack", slug="snack")
    db.session.add(cat)
    db.session.flush()
    p = Product(name=name, slug=slug, price=price, category_id=cat.id, cost_price=1000)
    db.session.add(p)
    db.session.flush()
    p.set_stock(default_branch_id(), stock)
    db.session.commit()
    return p


def mk_voucher(code, kind="fixed", value=5000, minimum=0, **kw):
    v = Voucher(code=code, discount_type=kind, discount_value=value, min_order_amount=minimum, usage_limit=kw.pop("usage_limit", None),
                used_count=kw.pop("used_count", 0), active=kw.pop("active", True), **kw)
    db.session.add(v)
    db.session.commit()
    return v


def login(app, email="khach@t.vn"):
    c = app.test_client()
    r = c.post("/tai-khoan/dang-nhap", data={"email": email, "password": PW})
    assert r.status_code == 302
    return c


AJAX = {"X-Requested-With": "XMLHttpRequest"}


# ======================= UNIT: Auth =======================

def test_ut_auth_04_password_7_chars_rejected():
    assert password_error("abc1234") == POLICY_TEXT


def test_ut_auth_13_gmail_local_part_5_chars_rejected():
    with pytest.raises(ValidationError) as e:
        gmail_only(None, SimpleNamespace(data="abcde@gmail.com"))
    assert "6–30" in str(e.value)


def _register_form(app, **over):
    data = {"full_name": "An", "email": "khachhang1@gmail.com", "phone": "0912345678",
            "password": "matkhau99x", "confirm_password": "matkhau99x"}
    data.update(over)
    with app.test_request_context("/tai-khoan/dang-ky", method="POST", data=data):
        form = RegisterForm()
        form.validate()
        return form


def test_ut_auth_16_full_name_2_chars_valid(app):
    assert not _register_form(app, full_name="An").full_name.errors


def test_ut_auth_17_full_name_1_char_rejected(app):
    assert _register_form(app, full_name="A").full_name.errors


def test_ut_auth_19_phone_9_digits_rejected(app):
    errs = _register_form(app, phone="091234567").phone.errors
    assert errs and "10 chữ số" in errs[0]


def test_ut_auth_20_valid_mobile_phone():
    assert is_valid_vn_phone("0912345678") is True


def test_ut_auth_21_prefix_01_invalid():
    assert is_valid_vn_phone("0123456789") is False


# ======================= UNIT: Voucher =======================

def test_ut_vou_04_percent_capped_by_max_discount(app):
    v = mk_voucher("PC10", kind="percent", value=10, max_discount_amount=20000)
    ok, _, d = v.compute_discount(500_000, branch_id=default_branch_id())
    assert ok and d == 20000


def test_ut_vou_05_fixed_not_over_subtotal(app):
    v = mk_voucher("F50K", kind="fixed", value=50000)
    ok, _, d = v.compute_discount(30_000, branch_id=default_branch_id())
    assert ok and d == 30000


def test_ut_vou_07_voucher_used_up(app):
    v = mk_voucher("HETLUOT", usage_limit=5, used_count=5)
    ok, msg, d = v.compute_discount(100_000, branch_id=default_branch_id())
    assert not ok and d == 0 and "hết lượt sử dụng" in msg


def test_ut_vou_08_voucher_inactive(app):
    v = mk_voucher("TAT", active=False)
    ok, msg, d = v.compute_discount(100_000, branch_id=default_branch_id())
    assert not ok and d == 0 and "không khả dụng" in msg


def test_ut_vou_10_one_use_per_customer(app):
    u = mk_user()
    v = mk_voucher("MOTLAN")
    o = Order(user_id=u.id, code="DH-U10", receiver_name="K", receiver_phone="0912345678", shipping_address="x",
              subtotal_amount=50000, total_amount=45000, status="pending")
    db.session.add(o)
    db.session.flush()
    db.session.add(OrderVoucher(order_id=o.id, voucher_code="MOTLAN", discount_amount=5000))
    db.session.commit()
    ok, msg, _ = v.compute_discount(100_000, user_id=u.id, branch_id=default_branch_id())
    assert not ok and "Mỗi mã chỉ được dùng 1 lần" in msg


# ======================= UNIT: Product / Order / Helper =======================

def test_ut_prd_02_no_sale_price_uses_price():
    p = Product(name="A", slug="a", price=20000, sale_price=None)
    assert p.final_price == 20000 and p.is_on_sale is False


def test_ut_prd_03_low_stock_at_boundary_10(app):
    p = mk_product(stock=10)
    assert p.is_low_stock is True


def test_ut_prd_04_not_low_stock_at_11(app):
    p = mk_product(stock=11)
    assert p.is_low_stock is False


def test_ut_ord_07_exchange_after_7_days_rejected():
    o = Order(status="completed", completed_at=datetime.utcnow() - timedelta(days=8), request_status=None)
    ok, why = can_request(o, "exchange")
    assert ok is False and "Đã quá 7 ngày" in why


def test_ut_hlp_05_receipt_code_format():
    assert generate_receipt_code(0) == "PN" + vn_now().strftime("%Y%m%d") + "001"


# ======================= INTEGRATION: Auth / Product =======================

def test_it_auth_05_register_duplicate_email(tmp_path):
    """Dùng app bật CSRF thật (template đăng ký cần csrf_token), giống test_security.py."""
    import re

    class CsrfCfg(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        WTF_CSRF_ENABLED = True
        BACKUP_FOLDER = str(tmp_path / "b")
        SYSTEM_UPLOAD_FOLDER = str(tmp_path / "s")
    app2 = create_app(CsrfCfg)
    with app2.app_context():
        mk_user(email="khachhang1@gmail.com")
        c = app2.test_client()
        html = c.get("/tai-khoan/dang-ky").get_data(as_text=True)
        tok = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html).group(1)
        r = c.post("/tai-khoan/dang-ky", data={
            "full_name": "Moi", "email": "khachhang1@gmail.com", "phone": "0912345678",
            "password": "matkhau99x", "confirm_password": "matkhau99x", "csrf_token": tok})
        assert "Email này đã được đăng ký." in r.get_data(as_text=True)
        assert User.query.filter_by(email="khachhang1@gmail.com").count() == 1


def test_it_prd_03_search_by_keyword(app):
    mk_product(name="Banh Oreo Vani", slug="oreo-vani")
    mk_product(name="Keo Deo Mut", slug="keo-deo")
    html = app.test_client().get("/san-pham/?q=oreo").get_data(as_text=True)
    assert "Banh Oreo Vani" in html and "Keo Deo Mut" not in html


def test_it_prd_04_suggest_needs_2_chars(app):
    for i in range(10):
        mk_product(name=f"Orbit {i}", slug=f"orbit-{i}")
    c = app.test_client()
    assert c.get("/san-pham/goi-y?q=o").get_json() == []
    data = c.get("/san-pham/goi-y?q=or").get_json()
    assert 0 < len(data) <= 8 and {"name", "slug", "price", "image"} <= set(data[0])


# ======================= INTEGRATION: Cart =======================

def test_it_cart_04_negative_quantity_rejected(app):
    u = mk_user(); p = mk_product()
    c = login(app)
    c.post(f"/gio-hang/them/{p.id}", data={"quantity": -1})
    item = CartItem.query.filter_by(user_id=u.id).first()
    assert item is None or item.quantity > 0   # nghi vấn lỗi: code hiện chấp nhận số âm


def test_it_cart_05_update_to_zero_removes_line(app):
    u = mk_user(); p = mk_product()
    db.session.add(CartItem(user_id=u.id, product_id=p.id, quantity=2)); db.session.commit()
    item_id = CartItem.query.first().id
    login(app).post(f"/gio-hang/cap-nhat/{item_id}", data={"quantity": 0})
    assert CartItem.query.filter_by(user_id=u.id).count() == 0


def test_it_cart_06_update_over_stock_rejected(app):
    u = mk_user(); p = mk_product(stock=5)
    db.session.add(CartItem(user_id=u.id, product_id=p.id, quantity=2)); db.session.commit()
    item_id = CartItem.query.first().id
    login(app).post(f"/gio-hang/cap-nhat/{item_id}", data={"quantity": 10})
    assert CartItem.query.get(item_id).quantity == 2   # nghi vấn lỗi: code hiện không kiểm tra tồn kho


def test_it_cart_07_remove_item_message(app):
    u = mk_user(); p = mk_product()
    db.session.add(CartItem(user_id=u.id, product_id=p.id, quantity=1)); db.session.commit()
    item_id = CartItem.query.first().id
    r = login(app).post(f"/gio-hang/xoa/{item_id}", follow_redirects=True)
    assert "Đã xóa sản phẩm khỏi giỏ hàng." in r.get_data(as_text=True)
    assert CartItem.query.count() == 0


def test_it_cart_08_cannot_touch_other_users_cart(app):
    a = mk_user("a@t.vn", "A"); mk_user("b@t.vn", "B"); p = mk_product()
    db.session.add(CartItem(user_id=a.id, product_id=p.id, quantity=1)); db.session.commit()
    item_id = CartItem.query.first().id
    r = login(app, "b@t.vn").post(f"/gio-hang/xoa/{item_id}")
    assert r.status_code == 404 and CartItem.query.count() == 1


# ======================= INTEGRATION: Voucher =======================

def _cart_with(app, qty=2, price=20000, stock=50):
    u = mk_user(); p = mk_product(price=price, stock=stock)
    db.session.add(CartItem(user_id=u.id, product_id=p.id, quantity=qty)); db.session.commit()
    return u, p


def test_it_vou_01_apply_valid_voucher(app):
    _cart_with(app); mk_voucher("TRU5K", value=5000)
    j = login(app).post("/don-hang/ap-dung-voucher", data={"voucher_code": "TRU5K"}, headers=AJAX).get_json()
    assert j["ok"] is True and j["discount"] == 5000 and j["total"] == 35000


def test_it_vou_02_unknown_code(app):
    _cart_with(app)
    j = login(app).post("/don-hang/ap-dung-voucher", data={"voucher_code": "KHONGCO"}, headers=AJAX).get_json()
    assert j["ok"] is False and "Mã voucher không tồn tại." in j["message"]


def test_it_vou_04_max_5_codes(app):
    _cart_with(app)
    for i in range(6):
        mk_voucher(f"M{i}", value=1000)
    c = login(app)
    for i in range(5):
        assert c.post("/don-hang/ap-dung-voucher", data={"voucher_code": f"M{i}"}, headers=AJAX).get_json()["ok"]
    j = c.post("/don-hang/ap-dung-voucher", data={"voucher_code": "M5"}, headers=AJAX).get_json()
    assert j["ok"] is False and "tối đa 5 mã" in j["message"]


def test_it_vou_05_same_code_not_applied_twice(app):
    _cart_with(app); mk_voucher("TRU5K", value=5000)
    c = login(app)
    c.post("/don-hang/ap-dung-voucher", data={"voucher_code": "TRU5K"}, headers=AJAX)
    j = c.post("/don-hang/ap-dung-voucher", data={"voucher_code": "TRU5K"}, headers=AJAX).get_json()
    assert j["ok"] is False and "Mã TRU5K đã được áp dụng rồi." in j["message"]


def test_it_vou_06_remove_one_and_clear_all(app):
    _cart_with(app); mk_voucher("A1", value=1000); mk_voucher("A2", value=2000)
    c = login(app)
    for code in ("A1", "A2"):
        c.post("/don-hang/ap-dung-voucher", data={"voucher_code": code}, headers=AJAX)
    j = c.post("/don-hang/go-voucher/A1", headers=AJAX).get_json()
    assert [x["code"] for x in j["applied"]] == ["A2"] and j["total"] == 38000
    j = c.post("/don-hang/go-tat-ca-voucher", headers=AJAX).get_json()
    assert j["applied"] == [] and j["total"] == 40000


def test_it_vou_07_save_voucher_to_wallet(app):
    u = mk_user(); v = mk_voucher("LUUMA", value=1000)
    c = login(app)
    c.post(f"/voucher/luu/{v.id}")
    assert SavedVoucher.query.filter_by(user_id=u.id, voucher_id=v.id).count() == 1
    assert "LUUMA" in c.get("/voucher/cua-toi").get_data(as_text=True)


# ======================= INTEGRATION: Checkout =======================

FORM = {"receiver_name": "Nguyen A", "receiver_phone": "0912345678", "shipping_address": "1 Pho Co", "payment_method": "cod"}


def test_it_chk_02_empty_cart_redirects(app):
    mk_user()
    r = login(app).get("/don-hang/thanh-toan", follow_redirects=True)
    assert "Giỏ hàng của bạn đang trống." in r.get_data(as_text=True)


def test_it_chk_03_missing_receiver_name(app):
    _cart_with(app)
    r = login(app).post("/don-hang/thanh-toan", data={**FORM, "receiver_name": ""})
    assert "Vui lòng điền đầy đủ thông tin giao hàng." in r.get_data(as_text=True)
    assert Order.query.count() == 0


def test_it_chk_04_bad_receiver_phone(app):
    _cart_with(app)
    r = login(app).post("/don-hang/thanh-toan", data={**FORM, "receiver_phone": "0123456789"})
    assert "không đúng định dạng VN" in r.get_data(as_text=True)
    assert Order.query.count() == 0


def test_it_chk_05_stock_gone_before_payment(app):
    _, p = _cart_with(app, qty=3, stock=10)
    p.set_stock(default_branch_id(), 1); db.session.commit()
    r = login(app).post("/don-hang/thanh-toan", data=FORM, follow_redirects=True)
    assert "không đủ hàng" in r.get_data(as_text=True)
    assert Order.query.count() == 0 and Product.query.get(p.id).stock_at(default_branch_id()) == 1


def test_it_chk_07_voucher_applied_on_order(app):
    _cart_with(app); v = mk_voucher("TRU10K", value=10000)
    c = login(app)
    c.post("/don-hang/ap-dung-voucher", data={"voucher_code": "TRU10K"}, headers=AJAX)
    c.post("/don-hang/thanh-toan", data=FORM)
    o = Order.query.one()
    assert o.discount_amount == 10000 and o.total_amount == 30000
    assert Voucher.query.get(v.id).used_count == 1


def test_it_chk_08_bank_transfer_without_payos(app, monkeypatch):
    from utils import payos_service
    monkeypatch.setattr(payos_service, "is_enabled", lambda: False)
    _cart_with(app)
    r = login(app).post("/don-hang/thanh-toan", data={**FORM, "payment_method": "bank_transfer"})
    assert "Chuyển khoản hiện chưa khả dụng" in r.get_data(as_text=True)
    assert Order.query.count() == 0


# ======================= INTEGRATION: Order / Review =======================

def _order(u, p, status="completed", code="DH-X1"):
    o = Order(user_id=u.id, code=code, receiver_name="K", receiver_phone="0912345678", shipping_address="x",
              subtotal_amount=p.price, total_amount=p.price, status=status,
              completed_at=datetime.utcnow() if status == "completed" else None)
    o.items.append(OrderItem(product_id=p.id, product_name=p.name, price=p.price, quantity=1, cost_price=1000))
    db.session.add(o); db.session.commit()
    return o


def test_it_ord_04_reason_too_short(app):
    u = mk_user(); p = mk_product(); o = _order(u, p, status="pending")
    r = login(app).post(f"/don-hang/yeu-cau/{o.code}", data={"request_type": "cancel", "reason": "hi"}, follow_redirects=True)
    assert "ít nhất 5 ký tự" in r.get_data(as_text=True)
    assert Order.query.get(o.id).request_status in (None, "")


def test_it_ord_05_rate_driver_after_delivery(app):
    u = mk_user(); p = mk_product(); o = _order(u, p)
    db.session.add(Shipment(order_id=o.id, tracking_code="SNKX1", status="delivered")); db.session.commit()
    login(app).post(f"/don-hang/danh-gia-tai-xe/{o.code}", data={"stars": 5, "comment": "Tot"})
    assert Order.query.get(o.id).shipment.driver_rating == 5


def test_it_rev_01_cannot_review_without_receiving(app):
    mk_user(); p = mk_product()
    r = login(app).post(f"/san-pham/{p.slug}/danh-gia", data={"rating": 5, "comment": "Ngon"}, follow_redirects=True)
    assert "cần nhận được sản phẩm" in r.get_data(as_text=True)
    assert Review.query.count() == 0


# ======================= Bổ sung: dấu * bắt buộc ở thanh toán, bộ lọc thô tục mở rộng =======================

def test_checkout_marks_required_fields_with_star(app):
    _cart_with(app)
    html = login(app).get("/don-hang/thanh-toan").get_data(as_text=True)
    for label in ("Họ tên người nhận", "Số điện thoại", "Địa chỉ giao hàng"):
        assert f'{label} <span class="text-danger"' in html
    assert "Ghi chú (tùy chọn)</label>" in html   # ô không bắt buộc thì không có dấu *


def test_profanity_filter_expanded_list():
    from utils.profanity import has_profanity
    for bad in ("địt mẹ shop", "vcl dở quá", "hàng như cứt", "đồ vô học", "con đĩ", "câm mồm", "VCLLLL", "thằng đần", "du ma"):
        assert has_profanity(bad), bad
    for ok in ("đồ ngủ mới mua", "đồ bò khô ngon", "đồ ăn hại dạ dày", "điểm cộng cho shop", "mô tô", "nước có cặn bã"):
        assert not has_profanity(ok), ok



# ======================= ST_STOCK_02: hàng quá hạn không bán được =======================

def test_st_stock_02_expired_goods_are_not_sellable(app):
    from models import Supplier, PhieuNhap, ChiTietPhieuNhap
    u = mk_user(); p = mk_product(stock=10); bid = default_branch_id()
    sup = Supplier(name="NCC Hạn")
    db.session.add(sup); db.session.flush()
    rc = PhieuNhap(code="PN-EXP-1", supplier_id=sup.id, created_by_id=u.id, branch_id=bid, status="completed", kind="purchase")
    lot = ChiTietPhieuNhap(product_id=p.id, quantity=6, received_quantity=6, import_price=1000,
                           expiry_date=vn_now().date() - timedelta(days=1), remaining_quantity=6)   # lô 6 cái đã hết hạn hôm qua
    rc.items.append(lot)
    db.session.add(rc); db.session.commit()

    assert p.expired_stock() == 6 and p.sellable_stock() == 4      # tồn 10 nhưng chỉ bán được 4
    c = login(app)
    j = c.post(f"/gio-hang/them/{p.id}", data={"quantity": 5}, headers=AJAX).get_json()
    assert j["ok"] is False and "Chỉ còn 4" in j["message"]        # đòi 5 > 4 bán được → bị từ chối
    assert c.post(f"/gio-hang/them/{p.id}", data={"quantity": 4}, headers=AJAX).get_json()["ok"] is True

    lot.remaining_quantity = 10; db.session.commit()               # toàn bộ tồn đều quá hạn
    assert Product.query.get(p.id).is_out_of_stock is True
    j = c.post(f"/gio-hang/them/{p.id}", data={"quantity": 1}, headers=AJAX).get_json()
    assert j["ok"] is False
