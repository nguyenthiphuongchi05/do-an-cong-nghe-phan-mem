"""Cập nhật tồn kho theo chi nhánh bằng câu UPDATE nguyên tử (không kiểu đọc rồi ghi)."""
from sqlalchemy import func, update as sa_update

from extensions import db
from models.branch import TonKho
from models.receipt import ChiTietPhieuNhap, PhieuNhap, LoXuat
from utils.timeutil import vn_now

EXPIRY_WARN_DAYS = 30  # còn dưới số ngày này thì cảnh báo vàng "sắp hết hạn"
MIN_SHELF_LIFE_DAYS = 30  # hàng nhập kho phải còn hạn dùng ít nhất số ngày này, ít hơn thì không nhận
RETURN_MIN_QTY = 10  # lô quá hạn còn từ số lượng này trở lên thì được trả nhà cung cấp, ít hơn thì chỉ hủy


def shelf_life_error(expiry_date, product_name=""):
    """Thông báo lỗi nếu hạn dùng còn quá ngắn để nhập kho; None nếu hợp lệ."""
    if expiry_date is None:
        return None
    days = (expiry_date - vn_now().date()).days
    if days < MIN_SHELF_LIFE_DAYS:
        what = f"đã quá hạn {-days} ngày" if days < 0 else f"chỉ còn {days} ngày"
        return (f"'{product_name}' có hạn dùng {expiry_date.strftime('%d/%m/%Y')} ({what}), ít hơn {MIN_SHELF_LIFE_DAYS} ngày "
                "nên không được nhập kho.")
    return None


def expired_lot_qty(product_id, branch_id):
    """Số hàng đã quá hạn dùng còn nằm trong kho của chi nhánh (tính theo lô nhập có theo dõi số còn lại).
    Hàng này vẫn nằm trong tồn kho nhưng KHÔNG được bán."""
    today = vn_now().date()
    total = (
        db.session.query(func.coalesce(func.sum(ChiTietPhieuNhap.remaining_quantity), 0))
        .join(PhieuNhap, PhieuNhap.id == ChiTietPhieuNhap.receipt_id)
        .filter(PhieuNhap.status == "completed", PhieuNhap.branch_id == branch_id,
                ChiTietPhieuNhap.product_id == product_id,
                ChiTietPhieuNhap.expiry_date.isnot(None), ChiTietPhieuNhap.expiry_date < today,
                ChiTietPhieuNhap.remaining_quantity > 0)
        .scalar()
    )
    return int(total or 0)


def consume_lots(product_id, branch_id, quantity, expired_first=False):
    """Trừ số còn lại của các lô khi xuất kho: lô hạn gần nhất (còn hạn) trước, lô không có hạn sau cùng.
    expired_first=True (xử lý hàng hỏng / hết hạn qua phiếu điều chỉnh): trừ lô đã quá hạn trước.
    Trả về danh sách các lô đã trừ: [(lot_id, số lượng, supplier_id, giá nhập, hạn dùng)]."""
    today = vn_now().date()
    rows = (
        db.session.query(ChiTietPhieuNhap, PhieuNhap.supplier_id)
        .join(PhieuNhap, PhieuNhap.id == ChiTietPhieuNhap.receipt_id)
        .filter(PhieuNhap.status == "completed", PhieuNhap.branch_id == branch_id,
                ChiTietPhieuNhap.product_id == product_id, ChiTietPhieuNhap.remaining_quantity > 0)
        .all()
    )
    def is_expired(lot):
        return lot.expiry_date is not None and lot.expiry_date < today
    def by_expiry(row):
        return (row[0].expiry_date is None, row[0].expiry_date or today)
    if expired_first:
        lots = [r for r in rows if is_expired(r[0])] + sorted([r for r in rows if not is_expired(r[0])], key=by_expiry)
    else:
        lots = sorted([r for r in rows if not is_expired(r[0])], key=by_expiry)
    need, takes = quantity, []
    for lot, supplier_id in lots:
        if need <= 0:
            break
        take = min(lot.remaining_quantity, need)
        lot.remaining_quantity -= take
        need -= take
        takes.append((lot.id, take, supplier_id, lot.import_price, lot.expiry_date))
    return takes


def record_lot_takes(ref_type, ref_id, takes):
    """Lưu lại các lô đã xuất cho một dòng đơn hàng / dòng chuyển kho (người gọi flush trước để có ref_id)."""
    for lot_id, qty, supplier_id, price, expiry in takes or []:
        db.session.add(LoXuat(ref_type=ref_type, ref_id=ref_id, lot_id=lot_id, quantity=qty,
                              supplier_id=supplier_id, import_price=price or 0, expiry_date=expiry))


def restore_lots(ref_type, ref_id):
    """Hoàn lại đúng các lô đã xuất (hủy đơn, thu hồi chuyển kho) rồi xóa bản ghi. Không đọc lô qua ORM
    mà dùng UPDATE cộng thêm, để không bị lọc theo chi nhánh của người đang đăng nhập."""
    for r in LoXuat.query.filter_by(ref_type=ref_type, ref_id=ref_id).all():
        db.session.execute(
            sa_update(ChiTietPhieuNhap).where(ChiTietPhieuNhap.id == r.lot_id)
            .values(remaining_quantity=func.coalesce(ChiTietPhieuNhap.remaining_quantity, 0) + r.quantity))
        db.session.delete(r)


def weighted_cost(old_cost, old_qty, new_price, new_qty):
    """Giá vốn bình quân gia quyền sau khi nhập thêm: (giá cũ x tồn cũ + giá nhập x SL nhập) / (tồn cũ + SL nhập)."""
    old_qty = max(int(old_qty or 0), 0)
    if not old_cost or old_qty == 0:
        return int(new_price)
    return int(round((old_cost * old_qty + new_price * new_qty) / (old_qty + new_qty)))


def deduct_stock(product_id, branch_id, quantity, include_expired=False, takes=None):
    """Trừ tồn: UPDATE ... SET quantity = quantity - n WHERE quantity >= n (+ phần hàng hết hạn không được bán).
    Trả về True nếu trừ được, False nếu không đủ hàng còn bán được (tránh bán vượt tồn khi nhiều người mua cùng lúc,
    và không bán hàng đã quá hạn dùng). include_expired=True chỉ dùng khi xử lý hủy hàng hết hạn."""
    blocked = 0 if include_expired else expired_lot_qty(product_id, branch_id)
    result = db.session.execute(
        sa_update(TonKho)
        .where(TonKho.product_id == product_id, TonKho.branch_id == branch_id, TonKho.quantity >= quantity + blocked)
        .values(quantity=TonKho.quantity - quantity)
    )
    if result.rowcount != 1:
        return False
    used = consume_lots(product_id, branch_id, quantity, expired_first=include_expired)
    if takes is not None:
        takes.extend(used)  # người gọi muốn biết đã lấy từ lô nào để hoàn lại / chuyển hạn dùng đi
    return True


def add_stock(product_id, branch_id, quantity):
    """Cộng tồn (hoàn kho, nhập kho). Chưa có dòng tồn của chi nhánh thì tạo mới."""
    result = db.session.execute(
        sa_update(TonKho)
        .where(TonKho.product_id == product_id, TonKho.branch_id == branch_id)
        .values(quantity=TonKho.quantity + quantity)
    )
    if result.rowcount == 0:
        db.session.add(TonKho(product_id=product_id, branch_id=branch_id, quantity=quantity))
