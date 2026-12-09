"""Hai voucher theo mức đơn: từ 2 triệu giảm 25%, từ 1 triệu giảm 18% (không có trần giảm)."""
from models.voucher import Voucher


def _v(code, pct, minimum):
    return Voucher(code=code, discount_type="percent", discount_value=pct, max_discount_amount=None,
                   min_order_amount=minimum, usage_limit=None, used_count=0, active=True, branch_id=None)


def test_giam25_from_2_million():
    v = _v("GIAM25", 25, 2_000_000)
    ok, _, d = v.compute_discount(2_000_000, branch_id=1)
    assert ok and d == 500_000
    ok, msg, d = v.compute_discount(1_999_999, branch_id=1)
    assert not ok and d == 0 and "2.000.000" in msg


def test_giam18_from_1_million():
    v = _v("GIAM18", 18, 1_000_000)
    ok, _, d = v.compute_discount(1_000_000, branch_id=1)
    assert ok and d == 180_000
    ok, _, d = v.compute_discount(3_000_000, branch_id=1)
    assert ok and d == 540_000  # không có trần giảm
    assert not v.compute_discount(999_999, branch_id=1)[0]
