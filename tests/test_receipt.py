"""Hóa đơn có món cân ký (số lượng lẻ), giảm thuế, giá đã gồm VAT; tổng là đúng số phải thanh toán in trên bill."""
from src.calc import compute_split
from src.pipeline import merge_receipts
from src.schemas import Item, Receipt, SplitPlan


def test_qty_le_doc_duoc():
    assert Item(name="Óc hương", qty=0.5, total=345000).qty == 0.5
    assert Item(name="Cua", qty="2,03", total=5663700).qty == 2.03
    assert Item(name="Bia", qty=4, total=92000).qty == 4
    for bad in (0, -1, None, "", "abc"):
        assert Item(name="X", qty=bad, total=1000).qty == 1


def test_tong_0_coi_nhu_khong_co():
    assert Receipt(items=[], total=0).total is None
    assert Receipt(items=[], total="8.000.000").total == 8000000


def _haisan() -> Receipt:
    # rút gọn từ bill hải sản thật: khuyến mại 50%, giảm thuế; tổng phải thanh toán in trên bill 8.031.570
    # (bớt tiền lẻ 31.570 lúc chuyển khoản không tính: chia đúng số phải thanh toán)
    items = [Item(name="Óc hương to", qty=0.5, total=345000), Item(name="CUA HOÀNG ĐẾ", qty=2.03, total=5663700),
             Item(name="Tôm hùm Alaska", qty=4.36, total=5188400), Item(name="Tôm chiên xù", qty=3, total=900000),
             Item(name="Bọ biển", qty=1.06, total=1908000), Item(name="Cua thịt", qty=1.86, total=1395000),
             Item(name="Cá Tầm", qty=1, total=350000), Item(name="Chả mực", qty=1, total=250000),
             Item(name="Nước ngọt lon", qty=4, total=52000), Item(name="bia ken", qty=4, total=92000),
             Item(name="Khăn lạnh", qty=8, total=16000)]
    return Receipt(items=items, discount=8080050 + 48480, total=8031570)


def test_tien_chia_dung_so_phai_thanh_toan():
    r = _haisan()
    members = ["A", "B", "C", "D", "E", "F"]
    res = compute_split(r, SplitPlan(), members, payer="A")
    assert res.total == 8031570
    assert sum(res.per_person.values()) == 8031570
    assert not res.warnings  # khớp tổng in, không cảnh báo


def test_thieu_khoan_giam_thi_canh_bao():
    r = _haisan().model_copy(update={"discount": 8080050})  # đọc sót giảm thuế
    res = compute_split(r, SplitPlan(), ["A", "B"], payer="A")
    assert res.total == 8080050
    assert any("khác tổng trên hóa đơn" in w for w in res.warnings)


def test_gop_bill_giu_qty_le():
    a = Receipt(items=[Item(name="Cua", qty=2.03, total=5663700)], total=5663700)
    b = Receipt(items=[Item(name="Trà", qty=2, total=60000)], total=60000)
    m = merge_receipts([a, b])
    assert [it.qty for it in m.items] == [2.03, 2]
    assert m.total == 5723700


# ---- luật sau AI: lấy tổng in trên bill làm gốc ----
from src.rules import clean_item_name, reconcile_receipt  # noqa: E402


def _emart(vat=38925) -> Receipt:
    # bill Emart: giá đã gồm VAT 8%, dòng "Thuế giá trị gia tăng 38,925" chỉ là ghi chú; khách trả 525.500
    rows = [("01) VAT08 CÂY LAU NHÀ MEGA MÂM INOX-VÀNG 8938507049951", 99900), ("VAT08 NGX POWER100 H.NƯỚC HOA 3.2KG TÚI", 109000),
            ("VAT08 NGX POWER100 NC HOA ĐẬM MÊ 3.2KG TÚI", 109000), ("VAT08 NRT ON1 BAMBOO CHARCOAL 500ML", 34700),
            ("VAT08 THẢM LAU CHÂN VẢI BỐ VN SILVA", 25000), ("VAT08 GHẾ MINI OVAL DUY TÂN", 25000),
            ("VAT08 MŨ BẢO HIỂM AGU A39", 99000), ("VAT08 KH.ƯỚT MAXCOOL CÓ MÙI OPTIMAL SI", 23900)]
    return Receipt(items=[Item(name=n, total=t) for n, t in rows], vat=vat, total=525500, store="Emart")


def test_vat_da_gom_trong_gia_thi_bo_ra():
    r, note = reconcile_receipt(_emart())
    assert r.vat == 0 and note and "VAT" in note
    assert compute_split(r, SplitPlan(), ["A", "B"], payer="A").total == 525500


def test_vat_cong_them_that_thi_giu_nguyen():
    # bill nướng mẫu: 1.389.000 + VAT 111.120 = 1.500.120 in trên bill
    r = Receipt(items=[Item(name="Ba chỉ", total=1389000)], vat=111120, total=1500120)
    assert reconcile_receipt(r) == (r, None)


def test_lech_kieu_khac_thi_khong_tu_sua():
    r = Receipt(items=[Item(name="Lẩu", total=500000)], vat=40000, total=600000)  # có thể sót món: để người dùng xem
    fixed, note = reconcile_receipt(r)
    assert note is None and fixed.vat == 40000
    assert reconcile_receipt(Receipt(items=[Item(name="Lẩu", total=1)], vat=5))[1] is None  # không có tổng in


def test_phi_da_gom_trong_gia():
    r = Receipt(items=[Item(name="Lẩu", total=500000)], service_fee=25000, total=500000)
    fixed, note = reconcile_receipt(r)
    assert fixed.service_fee == 0 and "phí" in note


def test_bo_ma_thue_ma_vach_khoi_ten():
    assert clean_item_name("01) VAT08 CÂY LAU NHÀ MEGA MÂM INOX-VÀNG 8938507049951") == "CÂY LAU NHÀ MEGA MÂM INOX-VÀNG"
    assert clean_item_name("VAT10 Bia Tiger") == "Bia Tiger"
    for keep in ("Lẩu Thái (lớn)", "2 Bia", "Pepsi 330ml", "Combo 199k"):
        assert clean_item_name(keep) == keep
    assert [it.name for it in reconcile_receipt(_emart())[0].items][:2] == ["CÂY LAU NHÀ MEGA MÂM INOX-VÀNG",
                                                                         "NGX POWER100 H.NƯỚC HOA 3.2KG TÚI"]
