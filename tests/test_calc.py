from src.calc import compute_split, distribute, norm
from src.schemas import Assignment, Item, Receipt, SplitPlan

MEMBERS = ["Nam", "Khanh", "Nhân"]


def receipt(**kw):
    items = [Item(name="Lẩu", total=400000), Item(name="Bia", total=200000), Item(name="Tráng miệng", total=60000)]
    return Receipt(items=kw.pop("items", items), **kw)


def test_distribute_sums_exactly():
    parts = distribute(100000, {"a": 1, "b": 1, "c": 1})
    assert sum(parts.values()) == 100000
    assert sorted(parts.values()) == [33333, 33333, 33334]


def test_equal_split_sums_to_total():
    res = compute_split(receipt(), SplitPlan(), MEMBERS)
    assert res.total == 660000 and sum(res.per_person.values()) == 660000


def test_nam_does_not_drink_beer():
    plan = SplitPlan(assignments=[Assignment(index=1, participants=["Khanh", "Nhân"])])
    res = compute_split(receipt(), plan, MEMBERS)
    assert res.per_person["Nam"] == 153333
    assert res.per_person["Khanh"] == 253334
    assert res.per_person["Nhân"] == 253333
    assert sum(res.per_person.values()) == 660000


def test_vat_and_service_split_proportionally():
    items = [Item(name="A", total=100000), Item(name="B", total=300000)]
    plan = SplitPlan(assignments=[Assignment(index=0, participants=["Nam"]), Assignment(index=1, participants=["Khanh"])])
    res = compute_split(Receipt(items=items, vat=40000), plan, ["Nam", "Khanh"])
    assert res.per_person == {"Nam": 110000, "Khanh": 330000}


def test_discount_is_subtracted():
    items = [Item(name="A", total=100000), Item(name="B", total=300000)]
    plan = SplitPlan(assignments=[Assignment(index=0, participants=["Nam"]), Assignment(index=1, participants=["Khanh"])])
    res = compute_split(Receipt(items=items, discount=40000), plan, ["Nam", "Khanh"])
    assert res.per_person == {"Nam": 90000, "Khanh": 270000}


def test_names_match_without_accents():
    assert norm("Nhân") == norm("nhan")
    plan = SplitPlan(assignments=[Assignment(index=1, participants=["khanh", "nhan"])])
    res = compute_split(receipt(), plan, MEMBERS)
    assert res.per_person["Nam"] == 153333 and not res.warnings


def test_unknown_name_warns_and_falls_back_to_everyone():
    plan = SplitPlan(assignments=[Assignment(index=1, participants=["Long"])])
    res = compute_split(receipt(), plan, MEMBERS)
    assert res.warnings and res.total == 660000


def test_total_mismatch_warns():
    res = compute_split(receipt(total=999), SplitPlan(), MEMBERS)
    assert any("khác tổng" in w for w in res.warnings)


# ---- Số liệu kèo "Lẩu Thái" trong đặc tả UI (mục 6) ----
LAU_THAI_MEMBERS = ["Nam", "Minh", "Lan", "Huy", "Thảo"]


def lau_thai():
    items = [
        Item(name="Lẩu Thái (lớn)", total=289000),   # 0
        Item(name="Ba chỉ bò Mỹ", qty=2, total=258000),  # 1
        Item(name="Tôm sú", total=159000),           # 2
        Item(name="Pizza hải sản", total=179000),    # 3
        Item(name="Trà đào", qty=5, total=175000),   # 4
        Item(name="Coca-Cola", qty=2, total=40000),  # 5
    ]
    # phí phục vụ 5% rồi VAT 8%: bill 1 (885.000) -> 118.590, bill 2 (215.000) -> 28.810
    receipt = Receipt(items=items, vat=118590 + 28810, total=1247400)
    plan = SplitPlan(
        assignments=[
            Assignment(index=2, participants=["Minh", "Lan", "Huy", "Thảo"]),  # Nam không ăn tôm
            Assignment(index=3, participants=["Lan", "Minh"]),                  # pizza của Lan với Minh
            Assignment(index=4, participants=["Huy"]),                          # Huy bao nước
            Assignment(index=5, participants=["Huy"]),
        ]
    )
    return receipt, plan


def test_round_half_up():
    from src.calc import round_half_up

    assert round_half_up(270629, 100) == 270600
    assert round_half_up(412946, 100) == 412900
    assert round_half_up(412950, 100) == 413000  # nửa thì lên
    assert round_half_up(123, 1) == 123


def test_lau_thai_matches_ui_spec_with_payer_rounding():
    receipt, plan = lau_thai()
    res = compute_split(receipt, plan, LAU_THAI_MEMBERS, payer="Nam")
    assert res.per_person == {"Nam": 124200, "Minh": 270600, "Lan": 270600, "Huy": 412900, "Thảo": 169100}
    assert res.total == 1247400 and not res.warnings


def test_lau_thai_without_payer_is_not_rounded_but_exact():
    receipt, plan = lau_thai()
    res = compute_split(receipt, plan, LAU_THAI_MEMBERS)
    assert res.total == 1247400
    assert res.per_person["Minh"] == 270629 and res.per_person["Huy"] == 412946


def test_payer_name_matches_without_accents():
    receipt, plan = lau_thai()
    res = compute_split(receipt, plan, LAU_THAI_MEMBERS, payer="nam")
    assert res.per_person["Nam"] == 124200


def test_unknown_payer_warns_and_does_not_round():
    receipt, plan = lau_thai()
    res = compute_split(receipt, plan, LAU_THAI_MEMBERS, payer="Long")
    assert any("Long" in w for w in res.warnings) and res.per_person["Minh"] == 270629


# ---- Bước 2: trọng số, chi tiết từng người, độ tin cậy ----
def test_weights_split_unequally():
    items = [Item(name="Lẩu", total=300000)]
    plan = SplitPlan(assignments=[Assignment(index=0, weights={"Nam": 2, "Khanh": 1})])
    res = compute_split(Receipt(items=items), plan, MEMBERS)
    assert res.per_person == {"Nam": 200000, "Khanh": 100000, "Nhân": 0}
    line = res.details["Nam"].lines[0]
    assert (line.share_num, line.share_den, line.amount) == (2, 3, 200000)


def test_weights_fill_participants_and_ignore_bad_weights():
    a = Assignment(index=0, weights={"Nam": 2, "Khanh": "x", "Nhân": 0})
    assert a.participants == ["Nam"] and a.weights == {"Nam": 2}


def test_details_lines_and_fractions():
    receipt_, plan = lau_thai()
    res = compute_split(receipt_, plan, LAU_THAI_MEMBERS, payer="Nam")
    minh = res.details["Minh"]
    shares = {l.name: (l.share_num, l.share_den) for l in minh.lines}
    assert shares["Lẩu Thái (lớn)"] == (1, 5) and shares["Tôm sú"] == (1, 4) and shares["Pizza hải sản"] == (1, 2)
    assert "Trà đào" not in shares  # Huy bao nước
    assert minh.subtotal == 238650 and minh.subtotal + minh.extras == 270600
    huy = res.details["Huy"]
    assert {l.name: (l.share_num, l.share_den) for l in huy.lines}["Trà đào"] == (1, 1)  # bao hết
    # chi tiết luôn cộng lại đúng số tiền của từng người
    for name, d in res.details.items():
        assert d.subtotal + d.extras == res.per_person[name]
        assert d.subtotal == sum(l.amount for l in d.lines)


def test_item_confidence_is_clamped_and_optional():
    assert Item(name="a", total=1).confidence is None
    assert Item(name="a", total=1, confidence="0,6").confidence == 0.6
    assert Item(name="a", total=1, confidence=7).confidence == 1.0
    assert Item(name="a", total=1, confidence="abc").confidence is None


def test_merge_receipts_sums_bills_and_renumbers_items():
    from src.pipeline import merge_receipts

    r1 = Receipt(items=[Item(name="A", total=100)], vat=10, total=110)
    r2 = Receipt(items=[Item(name="B", total=200)], service_fee=20, discount=5, total=215)
    m = merge_receipts([r1, r2])
    assert [i.name for i in m.items] == ["A", "B"]
    assert (m.vat, m.service_fee, m.discount, m.total) == (10, 20, 5, 325)
    assert merge_receipts([r1, Receipt(items=[], total=None)]).total is None
