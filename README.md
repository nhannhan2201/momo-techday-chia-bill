# Trợ lý chia bill (hướng A: AI chia, mỗi người tự chuyển qua VietQR)

Luồng: ảnh hóa đơn + giọng nói/chữ → AI hiểu → code tính tiền → gửi link riêng cho từng người, mỗi link có mã VietQR → người trả quét mã và bấm "Tôi đã chuyển" → người nhận bấm "Đã nhận".

```
ảnh ──► Model 1 read_receipt ─┐
                              ├─► Model 2 parse_split ─► calc (code tính tiền) ─► yêu cầu + VietQR
giọng ─► Model 3 transcribe ──┘
```

AI chỉ **hiểu** (ra JSON, không ra số tiền). `src/calc.py` tính tiền, tổng luôn khớp từng đồng.
Nếu Model 2 có câu hỏi thì bill ở trạng thái `needs_clarification` và **không gửi được yêu cầu** cho đến khi người dùng sửa câu chia.

## Cài đặt

```bash
conda activate moshimoshi
pip install -r requirements.txt
cp .env.example .env   # điền LLM_API_KEY, LLM_BASE_URL, OCR_MODEL, PARSE_MODEL, ASR_MODEL
```

## Chạy web app

```bash
uvicorn app.main:app --reload --port 8000
```

Mở http://localhost:8000 (trên điện thoại cùng wifi: `http://<ip máy>:8000`, chạy thêm `--host 0.0.0.0`).
Trang của từng người trả: `/pay/<token>` (link được tạo sau khi bấm "Gửi yêu cầu").

## Kiểm thử

```bash
python -m pytest -q                       # test tính tiền, API, VietQR (không cần key)
python run_batch.py data/cases_text.json  # 12 ca: ảnh + câu chữ
python run_batch.py data/cases_audio.json # 12 ca: ảnh + giọng nói
```

Mỗi lần gọi model được ghi vào `logs/tool_calls.jsonl` (tool, model, thời gian, vào, ra, lỗi).
Dữ liệu mẫu trong `data/` là dữ liệu tự tạo, không phải hóa đơn thật.

## Chụp ảnh mã QR nhận tiền

Ở bước tạo bill, người dùng chụp ảnh mã QR nhận tiền (của quán hoặc của người trả quán). `app/qrparse.py` đọc ảnh bằng OpenCV (không dùng model AI), kiểm tra mã CRC, tách ngân hàng (BIN), số tài khoản, tên và điền sẵn vào form. Không đọc được thì nhập tay.
Chỉ đọc mã VietQR chuyển tới tài khoản ngân hàng. Cấu trúc đọc theo hiểu biết về chuẩn NAPAS và mới thử với mã tự dựng, cần thử thêm với mã QR thật của nhiều ngân hàng.

## Tài khoản, bạn bè, nhóm, hộp thư

- Đăng ký, đăng nhập ở `/account` (mật khẩu băm scrypt, phiên bằng cookie). Kết bạn rồi tạo nhóm; chỉ thêm được người đã là bạn.
- Mỗi bill thuộc một nhóm. Người tạo bill là người trả quán và nhận tiền; chọn những ai tham gia bill đó (mặc định cả nhóm).
- Người tạo bill mới xem và sửa được bill. Mỗi thành viên thấy khoản của mình trong mục "Khoản tôi cần chuyển" ở trang chủ.
- Tài khoản demo: `SEED_DEMO=1 uvicorn app.main:app` hoặc `python -m app.seed` tạo `nhan`, `nam`, `khanh` (mật khẩu `demo123`, đổi bằng `DEMO_PASSWORD`). Khi deploy HTTPS, đặt `COOKIE_SECURE=1`.

## Tài khoản nhận tiền

Mỗi người lưu nhiều tài khoản nhận tiền ở `/account`: chụp ảnh QR (giữ nguyên nội dung QR gốc) hoặc nhập tay (chọn ngân hàng + số tài khoản). Ví MoMo bắt buộc chụp QR. Một tài khoản là mặc định. Khi tạo bill chọn tài khoản đã lưu, hoặc chụp QR/nhập tay riêng cho bill đó. Danh sách chỉ hiện số tài khoản đã che.

## Đối soát (kiểm tra tiền đã về)

Mỗi khoản có mã nội dung 6 ký tự (`code`) và QR đã có sẵn số tiền. Khi ngân hàng báo có tiền vào, `app/reconcile.py` chỉ tính khi **đúng mã và đúng số tiền** (khoản chuyển thành `received`). Mọi trường hợp khác (không có mã, sai số tiền, khoản đã nhận rồi) không tự tính mà vào hàng chờ kèm gợi ý lý do; người nhận gán tay (chỉ khi đúng số tiền) hoặc bỏ qua. Cùng một giao dịch gửi hai lần → bỏ qua lần sau. Bill chỉ "hoàn tất" khi mọi khoản đủ và tổng đã nhận bằng tổng cần thu. Nút "Tôi đã chuyển" của người trả chỉ là lời khai, không tính là tiền. Phần người nhận tự xác nhận được báo riêng với phần khớp từ ngân hàng.

- Webhook: `POST /api/webhook/bank`, bật bằng biến môi trường `WEBHOOK_SECRET`, gửi khóa trong header `Authorization: Apikey <khóa>` (hoặc `Bearer`, hoặc `secure-token`). Hiểu hai dạng JSON giống SePay (một giao dịch) và Casso (`{"data": [...]}`). **Dạng dữ liệu viết theo hiểu biết về tài liệu hai dịch vụ, chưa thử với webhook thật**; ngân hàng nào được hỗ trợ, độ trễ, giá cũng chưa kiểm chứng. Cần địa chỉ HTTPS công khai.
- `DEMO_MODE=1`: bật nút "Mô phỏng đã chuyển" ở trang thanh toán, tạo một giao dịch giả đúng số tiền và mã, đi qua đúng đường đối soát (dành cho giám khảo không chuyển tiền thật được). Nhớ nói rõ trong tài liệu nộp.
- Tài khoản không có webhook (như ví MoMo) vẫn dùng được: người nhận bấm "Đã nhận (xác nhận tay)".
- Chỉ khớp theo mã nội dung, không kiểm tra số tài khoản trong giao dịch; nếu người trả sửa hoặc ngân hàng cắt mất mã thì giao dịch vào hàng chờ.

## Giới hạn hiện tại (cần biết)

- **Không giữ hay chuyển tiền.** App chỉ tạo yêu cầu và mã QR; mỗi người tự chuyển bằng app ngân hàng hoặc MoMo của mình. App không tự biết ai đã chuyển: nút "Tôi đã chuyển" chỉ là lời khai, tiền chỉ được tính khi webhook khớp mã và đúng số tiền, hoặc người nhận xác nhận tay.
- **Mã QR từng khoản** được tạo ngay trong app (không gọi dịch vụ ngoài) từ mã QR gốc của người nhận hoặc từ ngân hàng + số tài khoản, kèm số tiền và một mã nội dung 6 ký tự riêng cho từng khoản. Đã quét thử thành công QR con dựng từ mã MoMo; chưa thử với các ngân hàng khác, và chưa kiểm chứng app có hiện nội dung chuyển khoản hay không.
- **Danh sách mã BIN ngân hàng** trong `app/banks.py` viết theo hiểu biết của mình, chưa đối chiếu danh sách chính thức. Có thể nhập thẳng BIN 6 số.
- **Tài khoản nhận tiền** (mục dưới) chưa có xác minh tự động: mọi tài khoản đang ở mức "người nhận tự xác nhận".
- **Gợi ý tên cho model giọng nói** (`prompt`) hiện không được nhà cung cấp nhận, code tự rơi về không có gợi ý. Vì vậy tên ngắn như "An" vẫn có thể bị nghe thành "ăn"; người dùng sửa ở ô câu chia.
- **Đăng nhập chưa chặt:** chưa giới hạn số lần đăng nhập sai, chưa giới hạn đăng ký và số bill mỗi người (mỗi bill gọi model bằng key của bạn). Cần làm trước khi mở công khai. Link thanh toán `/pay/<token>` ai có link là mở được.
- **Chưa có nút thêm thành viên vào nhóm có sẵn trên giao diện** (server đã có `POST /api/groups/{id}/members`). Chưa có thông báo đẩy, chỉ có hộp thư trong app.
- **Chưa ghi âm trực tiếp trên web.** Hiện chỉ gõ chữ hoặc tải file âm thanh.
- Ảnh hóa đơn và dữ liệu đi qua dịch vụ trung gian của nhà cung cấp model. Dùng dữ liệu giả khi demo và ghi rõ trong tài liệu nộp.

## Việc còn lại (gợi ý cho nhóm)

1. Deploy online (cần ổ đĩa lưu bền, một worker, HTTPS), đặt `COOKIE_SECURE=1`, `DEMO_MODE=1`, `WEBHOOK_SECRET`.
2. Giới hạn chi phí và chống dò mật khẩu (xem giới hạn trên).
3. Thử webhook SePay hoặc Casso thật (dạng dữ liệu trong `app/reconcile.py` mới viết theo tài liệu, chưa thử); kiểm tra ngân hàng nào được hỗ trợ.
4. Quét thử QR do app tạo bằng MoMo và vài app ngân hàng, xem có hiện mã nội dung không; đối chiếu `app/banks.py`.
5. Nút thêm thành viên vào nhóm, ghi âm trực tiếp trên web, thẻ tổng kết "wrapped" (tùy chọn).
6. Tài liệu nộp: PDF hướng dẫn 1 trang kèm tài khoản thử, slide, video, README liệt kê công cụ AI (model gọi qua dịch vụ trung gian, ghi rõ).
