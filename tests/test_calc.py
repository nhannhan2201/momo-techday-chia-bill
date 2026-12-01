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
