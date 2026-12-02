"""Từ điển những chữ hay gặp trên bill quán Trung, Nhật, Hàn, Thái và tiếng Anh ở Việt Nam.

Mỗi nhóm là một loại dòng trên bill, model đọc bill tra bảng này để biết dòng đó điền vào ô nào.
Chỉ giữ những chữ thật sự hay gặp; thêm chữ mới thì thêm vào đúng nhóm, prompt tự cập nhật.
"""

# (ô JSON hoặc cách xử lý, ý nghĩa, các chữ hay gặp)
TERMS: list[tuple[str, str, dict[str, str]]] = [
    ("total", "Tổng PHẢI THANH TOÁN", {
        "Trung": "合计, 总计, 应付, 应收金额, 总额",
        "Nhật": "合計, お会計, ご請求額, 総計",
        "Hàn": "합계, 총액, 총합계, 결제금액, 받을금액",
        "Thái": "รวมทั้งสิ้น, ยอดสุทธิ, ยอดรวม, ยอดชำระ",
        "Anh": "Total, Grand Total, Amount Due, Net Total, Total Payment",
    }),
    ("bỏ qua (tạm tính, chỉ để tự kiểm tra)", "Tạm tính trước thuế, phí, giảm giá", {
        "Trung": "小计, 消费金额, 原价",
        "Nhật": "小計",
        "Hàn": "소계, 공급가액",
        "Thái": "รวมเงิน, ยอดก่อนภาษี",
        "Anh": "Subtotal, Sub-total, Gross",
    }),
    ("vat", "Thuế (nhiều dòng thuế thì cộng lại)", {
        "Trung": "税, 税额, 税金, 增值税",
        "Nhật": "消費税, 税, 外税 (thuế cộng thêm)",
        "Hàn": "부가세, 부가가치세, 세금",
        "Thái": "ภาษีมูลค่าเพิ่ม, ภาษี, VAT 7%",
        "Anh": "VAT, Tax, Sales Tax",
    }),
    ("vat = 0 (giá đã gồm thuế)", "Giá ĐÃ GỒM thuế, dòng thuế chỉ để báo", {
        "Trung": "含税, 价内税",
        "Nhật": "税込, 内税, (内)消費税",
        "Hàn": "VAT 포함, 부가세 포함",
        "Thái": "รวมภาษีแล้ว, ราคารวม VAT",
        "Anh": "Incl. VAT, VAT included, Tax included",
    }),
    ("service_fee", "Phí phục vụ", {
        "Trung": "服务费, 茶位费, 包间费 (phí phòng)",
        "Nhật": "サービス料, 席料, チャージ",
        "Hàn": "봉사료, 서비스료",
        "Thái": "ค่าบริการ, Service 10%",
        "Anh": "Service Charge, SVC, SC",
    }),
    ("discount", "Giảm giá (số dương)", {
        "Trung": "折扣, 优惠, 减免, 打折",
        "Nhật": "割引, 値引, 値引き, クーポン",
        "Hàn": "할인, 쿠폰",
        "Thái": "ส่วนลด",
        "Anh": "Discount, Promotion, Voucher, Coupon, % OFF",
    }),
    ("bỏ qua (cách trả tiền)", "Tiền khách đưa, cách trả, tiền thối: KHÔNG phải giảm giá, KHÔNG đổi tổng", {
        "Trung": "实收, 实付, 现金, 刷卡, 微信, 支付宝, 找零, 找赎",
        "Nhật": "お預かり, お預り, 現金, クレジット, お釣り, おつり",
        "Hàn": "받은금액, 현금, 카드, 거스름돈",
        "Thái": "รับเงิน, เงินสด, บัตร, เงินทอน",
        "Anh": "Cash, Card, Paid, Tendered, Change",
    }),
    ("đầu cột món", "Tên món · số lượng · đơn giá · thành tiền", {
        "Trung": "品名/菜名 · 数量 · 单价 · 金额",
        "Nhật": "品名 · 数量 · 単価 · 金額",
        "Hàn": "메뉴/품명 · 수량 · 단가 · 금액",
        "Thái": "รายการ · จำนวน · ราคา/หน่วย · จำนวนเงิน",
        "Anh": "Item/Description · Qty · Unit Price · Amount",
    }),
    ("món (giữ trong tên)", "Nửa phần, món tặng (giá 0), món khuyến mại (giá in đã giảm, VẪN LÀ MÓN)", {
        "Trung": "半份 (nửa phần), 赠送/免费 (tặng), 特价 (khuyến mại)",
        "Nhật": "ハーフ (nửa phần), サービス (tặng)",
        "Hàn": "반 (nửa), 서비스 (tặng)",
        "Thái": "ครึ่ง (nửa), ฟรี (tặng)",
        "Anh": "Half, Free, FOC, Complimentary, Promo",
    }),
    ("bỏ qua", "Số khách, số bàn, thu ngân, giờ vào ra", {
        "Trung": "人数, 桌号, 收银员, 开台时间",
        "Nhật": "人数, 卓番, テーブル, 担当",
        "Hàn": "인원, 테이블, 담당",
        "Thái": "จำนวนคน, โต๊ะ, พนักงาน",
        "Anh": "Guests, Pax, Table, Cashier, Server",
    }),
]

# quy ước riêng không tra theo từ được
NOTES = [
    "\"N折\" (tiếng Trung) nghĩa là trả N/10 giá: 9折 = giảm 10%, 85折 = giảm 15%. Nếu bill đã in số tiền giảm thì lấy số in,"
    " không tự tính lại.",
    "Bill song ngữ (ví dụ \"合计(Tổng tiền)\") thì đọc theo nghĩa, hai chữ là cùng một dòng.",
    "Dòng có nhãn \"【Giảm giá】\", \"【特价】\", \"Promo\" đứng TRƯỚC tên món là món đang khuyến mại: vẫn là một món với giá in"
    " trên dòng, KHÔNG phải dòng giảm giá.",
    "Các dòng không có giá nằm ngay dưới một món (ví dụ thành phần của set lẩu) là chi tiết của món đó, không phải món riêng.",
]


def prompt_block() -> str:
    """Bảng tra gọn để chèn vào prompt đọc bill."""
    lines = ["Từ điển chữ nước ngoài hay gặp trên bill (tra để biết dòng đó điền vào ô nào):"]
    for field, meaning, langs in TERMS:
        lines.append(f"- {meaning} -> {field}: " + "; ".join(f"{lang} {words}" for lang, words in langs.items()))
    lines += [f"- {n}" for n in NOTES]
    return "\n".join(lines)
