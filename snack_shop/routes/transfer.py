"""Chuyển hàng giữa các chi nhánh (Quản lý), có bước xác nhận nhận hàng.

Gửi: trừ kho chi nhánh gửi, phiếu ở trạng thái "đang chuyển".
Nhận: chi nhánh nhận xác nhận -> cộng kho chi nhánh nhận.
Hủy: chi nhánh gửi thu hồi hoặc chi nhánh nhận từ chối -> hoàn lại kho chi nhánh gửi.
Mỗi bước chuyển trạng thái bằng UPDATE có điều kiện (status = 'in_transit') nên không bị xử lý 2 lần khi bấm đồng thời.
"""
from datetime import datetime

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from sqlalchemy import update as sa_update

from extensions import db
from models import ChiNhanh, ChuyenKho, ChiTietChuyenKho, Product, PhieuNhap, ChiTietPhieuNhap, LoXuat
from utils.audit import log_event
from utils.branch import write_branch_id, current_branch_id
from utils.decorators import permission_required
from utils.inventory import deduct_stock, add_stock, record_lot_takes, restore_lots

transfer_bp = Blueprint("transfer", __name__)


def _claim(transfer, new_status, note=None):
    """Chuyển phiếu từ 'đang chuyển' sang trạng thái mới; trả về True nếu mình là người xử lý trước."""
    res = db.session.execute(
        sa_update(ChuyenKho).where(ChuyenKho.id == transfer.id, ChuyenKho.status == "in_transit")
        .values(status=new_status, handled_by_id=current_user.id, handled_at=datetime.utcnow(), response_note=note))
    return res.rowcount == 1


@transfer_bp.route("/admin/chuyen-kho")
@login_required
@permission_required("stock.transfer")
def transfers():
    q = ChuyenKho.query
    bid = current_branch_id()
    if bid:  # chỉ thấy các lần chuyển đi hoặc đến chi nhánh của mình
        q = q.filter(db.or_(ChuyenKho.from_branch_id == bid, ChuyenKho.to_branch_id == bid))
    status = request.args.get("status", "")
    if status in ChuyenKho.STATUS_LABELS:
        q = q.filter(ChuyenKho.status == status)
    rows = q.order_by(ChuyenKho.created_at.desc(), ChuyenKho.id.desc()).limit(200).all()
    return render_template("admin/transfers.html", rows=rows, branch_id=bid, status=status)


@transfer_bp.route("/admin/chuyen-kho/tao", methods=["GET", "POST"])
@login_required
@permission_required("stock.transfer")
def create_transfer():
    src = write_branch_id()
    if current_branch_id() is None:
        flash("Hãy chọn chi nhánh gửi (thanh chọn chi nhánh phía trên) trước khi chuyển kho.", "warning")
        return redirect(url_for("transfer.transfers"))
    src_branch = db.session.get(ChiNhanh, src)
    dests = [b for b in ChiNhanh.query.filter_by(is_active=True).order_by(ChiNhanh.id).all() if b.id != src]
    products = [p for p in Product.query.order_by(Product.name).all() if p.stock_at(src) > 0]

    def page():
        return render_template("admin/transfer-form.html", src=src_branch, dests=dests, products=products)

    if request.method == "POST":
        try:
            to_id = int(request.form.get("to_branch_id", ""))
            pids = [int(x) for x in request.form.getlist("product_id") if x.strip()]
            qtys = [int(x) for x in request.form.getlist("quantity") if x.strip()]
        except ValueError:
            flash("Dữ liệu không hợp lệ.", "danger")
            return page()
        dest = db.session.get(ChiNhanh, to_id)
        if not dest or not dest.is_active or dest.id == src:
            flash("Chi nhánh nhận không hợp lệ.", "danger")
            return page()
        if not pids or len(pids) != len(qtys):
            flash("Hãy thêm ít nhất một dòng sản phẩm kèm số lượng.", "danger")
            return page()
        wanted = {}  # gộp các dòng trùng sản phẩm
        for pid, qty in zip(pids, qtys):
            if qty <= 0:
                flash("Số lượng mỗi dòng phải lớn hơn 0.", "danger")
                return page()
            wanted[pid] = wanted.get(pid, 0) + qty
        products_by_id = {pid: db.session.get(Product, pid) for pid in wanted}
        if any(pr is None for pr in products_by_id.values()):
            flash("Có sản phẩm không hợp lệ.", "danger")
            return page()
        line_takes = {}  # sản phẩm -> các lô đã lấy (để chi nhánh nhận được hạn dùng, và hoàn đúng lô nếu hủy)
        for pid, qty in wanted.items():
            line_takes[pid] = []
            if not deduct_stock(pid, src, qty, takes=line_takes[pid]):
                db.session.rollback()  # hoàn lại các dòng đã trừ trước đó, phiếu chỉ gửi khi đủ hàng cho mọi dòng
                flash(f"{src_branch.name} không đủ hàng cho {products_by_id[pid].name} (còn {products_by_id[pid].stock_at(src)}). Phiếu chưa được gửi.", "danger")
                return page()
        today = datetime.utcnow().strftime("%Y%m%d")
        count = ChuyenKho.query.filter(ChuyenKho.code.like(f"CK{today}-%")).count()
        first_pid = next(iter(wanted))
        t = ChuyenKho(code=f"CK{today}-{count + 1:03d}", product_id=first_pid, from_branch_id=src, to_branch_id=dest.id,
                      quantity=sum(wanted.values()), note=(request.form.get("note") or "").strip()[:255] or None,
                      created_by_id=current_user.id, status="in_transit")
        for pid, qty in wanted.items():
            t.items.append(ChiTietChuyenKho(product_id=pid, quantity=qty))
        db.session.add(t)
        db.session.flush()  # có id của từng dòng để ghi lại lô đã lấy
        for item in t.items:
            record_lot_takes("transfer_item", item.id, line_takes[item.product_id])
        db.session.commit()
        summary = ", ".join(f"{q} x {products_by_id[pid].name}" for pid, q in wanted.items())
        log_event("stock_transfer", f"Gửi {summary}: {src_branch.code} -> {dest.code} ({t.code})", category="inventory")
        flash(f"Đã gửi {len(wanted)} sản phẩm sang {dest.name}. Chờ chi nhánh nhận xác nhận.", "success")
        return redirect(url_for("transfer.transfers"))
    return page()


def _load(transfer_id):
    t = db.session.get(ChuyenKho, transfer_id) or ChuyenKho.query.get_or_404(transfer_id)
    bid = current_branch_id()
    if bid and bid not in (t.from_branch_id, t.to_branch_id):
        from flask import abort
        abort(404)
    return t, bid


def _create_received_lots(t):
    """Chi nhánh nhận: tạo phiếu nhập kiểu 'nhận chuyển kho' chứa các lô hàng vừa nhận, giữ nguyên hạn dùng
    và giá nhập của lô gốc (mỗi nhà cung cấp một phiếu). Nhờ vậy hàng chuyển đến vẫn bị cảnh báo / chặn bán khi hết hạn."""
    by_supplier, n = {}, 0
    for item in t.items:
        for r in LoXuat.query.filter_by(ref_type="transfer_item", ref_id=item.id).all():
            by_supplier.setdefault(r.supplier_id, []).append((item.product_id, r))
    now = datetime.utcnow()
    for supplier_id, rows in by_supplier.items():
        if not supplier_id:
            for _, r in rows:
                db.session.delete(r)
            continue
        n += 1
        receipt = PhieuNhap(
            code=f"NK{t.code[2:]}-{n}", supplier_id=supplier_id, created_by_id=current_user.id, received_by_id=current_user.id,
            branch_id=t.to_branch_id, status="completed", kind="transfer", transfer_id=t.id, received_at=now,
            note=f"Nhận chuyển kho {t.code} từ {t.from_branch.name}")
        total = 0
        for pid, r in rows:
            receipt.items.append(ChiTietPhieuNhap(product_id=pid, quantity=r.quantity, received_quantity=r.quantity,
                                                  remaining_quantity=r.quantity, import_price=r.import_price,
                                                  expiry_date=r.expiry_date))
            total += r.quantity * r.import_price
            db.session.delete(r)
        receipt.total_amount = total
        db.session.add(receipt)


@transfer_bp.route("/admin/chuyen-kho/<int:transfer_id>/nhan", methods=["POST"])
@login_required
@permission_required("stock.transfer")
def receive_transfer(transfer_id):
    t, bid = _load(transfer_id)
    if bid != t.to_branch_id:
        flash("Chỉ chi nhánh nhận mới xác nhận được đã nhận hàng.", "danger")
    elif not _claim(t, "received"):
        db.session.rollback()
        flash("Phiếu này đã được xử lý rồi.", "warning")
    else:
        for prod, qty in t.lines:
            add_stock(prod.id, t.to_branch_id, qty)
        _create_received_lots(t)  # hàng nhận về mang theo hạn dùng của từng lô
        db.session.commit()
        log_event("stock_transfer_receive", f"Nhận {len(t.lines)} sản phẩm ({t.total_quantity} đơn vị) từ {t.from_branch.code} ({t.code})",
                  category="inventory")
        flash("Đã xác nhận nhận hàng, tồn kho chi nhánh đã được cộng.", "success")
    return redirect(url_for("transfer.transfers"))


@transfer_bp.route("/admin/chuyen-kho/<int:transfer_id>/huy", methods=["POST"])
@login_required
@permission_required("stock.transfer")
def cancel_transfer(transfer_id):
    t, bid = _load(transfer_id)
    reason = (request.form.get("reason") or "").strip()[:255]
    if bid not in (t.from_branch_id, t.to_branch_id):
        flash("Bạn không thuộc chi nhánh liên quan đến phiếu này.", "danger")
    elif bid == t.to_branch_id and not reason:
        flash("Từ chối nhận hàng cần ghi lý do.", "danger")
    elif not _claim(t, "cancelled", reason or "Chi nhánh gửi thu hồi"):
        db.session.rollback()
        flash("Phiếu này đã được xử lý rồi.", "warning")
    else:
        for prod, qty in t.lines:
            add_stock(prod.id, t.from_branch_id, qty)  # hoàn lại kho chi nhánh gửi
        for item in t.items:
            restore_lots("transfer_item", item.id)  # hoàn đúng lô (và hạn dùng) đã lấy
        db.session.commit()
        log_event("stock_transfer_cancel", f"Hủy chuyển kho {t.code} ({len(t.lines)} sản phẩm, {t.total_quantity} đơn vị), hoàn kho {t.from_branch.code}",
                  category="inventory", level="warning")
        flash("Đã hủy phiếu chuyển kho, hàng được hoàn lại chi nhánh gửi.", "success")
    return redirect(url_for("transfer.transfers"))
