# Trợ lý chia bill (hướng A: AI chia, mỗi người tự chuyển qua VietQR)

Luồng: ảnh hóa đơn + giọng nói/chữ → AI hiểu → code tính tiền → gửi link riêng cho từng người, mỗi link có mã VietQR → người trả quét mã và bấm "Tôi đã chuyển" → người nhận bấm "Đã nhận".

```
ảnh ──► Model 1 read_receipt ─┐
                              ├─► Model 2 parse_split ─► calc (code tính tiền) ─► yêu cầu + VietQR
giọng ─► Model 3 transcribe ──┘
```

> **Đồng đội đọc phần [Tiến độ so với kế hoạch](#tiến-độ-so-với-kế-hoạch) và [Lời khuyên](#lời-khuyên-cho-đồng-đội) trước.**
> Sản phẩm cuối là **app Android viết bằng Jetpack Compose**, gọi backend này qua API. Giao diện web trong `web/` chỉ là bản thử và đường dự phòng cho người chưa cài app.

AI chỉ **hiểu** (ra JSON, không ra số tiền). `src/calc.py` tính tiền, tổng luôn khớp từng đồng.
Nếu Model 2 có câu hỏi thì bill ở trạng thái `needs_clarification` và **không gửi được yêu cầu** cho đến khi người dùng sửa câu chia.

## Cài đặt

```bash
conda activate moshimoshi
pip install -r requirements.txt
cp .env.example .env   # điền LLM_API_KEY, LLM_BASE_URL, OCR_MODEL, PARSE_MODEL, ASR_MODEL
```

**Cấu hình đang dùng khi thử** (nhà cung cấp trung gian ViLao, tương thích OpenAI). **Không bao giờ commit `.env` hay dán key vào chat hoặc ảnh chụp màn hình**; mỗi người tự tạo key riêng:

```
LLM_BASE_URL=https://api.vilao.ai/v1
OCR_MODEL=kaiz/deepseek-ai/deepseek-v4.1-flash-1017   # DeepSeek đọc được ảnh hóa đơn
PARSE_MODEL=kaiz/deepseek-ai/deepseek-v4.1-flash-1017  # hiểu câu chia, viết lời nhắc nợ
ASR_MODEL=mgr/grok-stt                                 # giọng nói thành chữ
SEED_DEMO=1        # tạo sẵn tài khoản nhan / nam / khanh (mật khẩu demo123)
DEMO_MODE=1        # bật nút "Mô phỏng đã chuyển"
```

Một key ViLao chỉ gọi được những model đã "subscribe" cho key đó (lỗi 403 "Please subscribe to model" là do thiếu). Xem model của key: `GET {LLM_BASE_URL}/models`.

## Chạy web app

```bash
uvicorn app.main:app --reload --port 8000
```

Mở http://localhost:8000 (trên điện thoại cùng wifi: `http://<ip máy>:8000`, chạy thêm `--host 0.0.0.0`).
Trang của từng người trả: `/pay/<token>` (link được tạo sau khi bấm "Gửi yêu cầu").

## Cách tính tiền (khớp đặc tả UI mục 6)

`src/calc.py`, không có AI trong khâu này:
- Chia từng món theo người (đều, hoặc theo **số phần** `weights`, ví dụ "An ăn gấp đôi Bình"; "bao hết" = một người chịu cả món).
- VAT, phí phục vụ, giảm giá chia theo tỷ lệ phần món của từng người (ai ăn nhiều chịu phí nhiều hơn).
- Khi truyền `payer` (người trả quán): mọi người khác **làm tròn đến 100đ**, người trả quán **gánh phần lẻ**, tổng vẫn khớp từng đồng.
- `result.details[tên]` cho từng người: tiền món, phần phí/VAT/làm tròn, và danh sách dòng "món, số phần (ví dụ 1/5), số tiền". Dùng để hiện chip "Lẩu ⅕" ở màn 3 và bảng chi tiết ở màn 6.
- Test bằng đúng số liệu kèo "Lẩu Thái" của đặc tả (Minh 270.600, Huy 412.900, Thảo 169.100, Nam 124.200): `tests/test_calc.py`.

## Kèo gồm nhiều bill, nhiều ảnh

`POST /api/bills` nhận nhiều trường `image` và `bill_of` (số thứ tự bill của từng ảnh, ví dụ `0,0,1` = hai ảnh đầu cùng một bill, ảnh thứ ba là bill thứ hai). Mỗi bill gọi OCR một lần (nhiều ảnh gửi chung, model gộp và không đếm trùng dòng chụp chồng). Bản ghi có `bills` (từng bill) và `receipt` (đã gộp, món đánh số liên tục; đây là nguồn đúng khi hiển thị và sửa). Mỗi món có `confidence` (0 đến 1): dưới 0,7 thì app nên hiện "AI chưa chắc". Thêm trường `title` để đặt tên kèo.

## API cho app Compose

Đăng nhập: `POST /api/auth/login` hoặc `/auth/register` trả `token`; mọi lời gọi sau gửi header `Authorization: Bearer <token>` (web vẫn dùng cookie). Tài liệu tương tác của FastAPI ở `/docs`.

| Màn trong đặc tả | Endpoint |
|---|---|
| Trang chủ | `GET /api/home` (chờ thu, đang nợ, thông báo chưa đọc, 3 kèo gần đây) |
| Danh sách chờ thu / đang nợ | `GET /api/home/receivable`, `GET /api/home/payable` |
| Tạo kèo (chụp bill, chọn người, nói cách chia) | `POST /api/bills` (nhiều ảnh, `text` hoặc `audio`), `POST /api/bills/{id}/split` |
| Chốt, gửi link | `POST /api/bills/{id}/request` |
| Theo dõi thanh toán | `GET /api/bills/{id}/tracking` (tiến độ, bục "ai trả nhanh nhất", ai còn nợ) |
| Nhắc nợ khéo/lầy | `POST /api/bills/{id}/remind` body `{member?, tone: "khéo"/"lầy"}` (AI viết, mỗi người tối đa 1 lần / 12 giờ) |
| Màn của người được chia | `GET /api/pay/{token}` (chi tiết từng dòng), `POST …/agree` (đồng ý phần này), `POST …/paid` (tôi đã chuyển) |
| Thông báo | `GET /api/notifications`, `GET /api/notifications/count`, `POST /api/notifications/read` |
| Bạn bè, nhóm, tài khoản nhận tiền | `/api/friends/*`, `/api/groups/*`, `/api/payees/*` (đã có từ trước) |

Chip trạng thái trả sẵn mã và nhãn tiếng Việt (`state.code`: `not_opened`, `opened`, `agreed`, `claimed_paid`, `received`).

## Tiến độ so với kế hoạch

Cập nhật lần cuối khi hoàn thành bước API. Kế hoạch gốc có 11 bước (0 đến 10).

| # | Việc | Trạng thái |
|---|---|---|
| 0 | Cấu hình model và key (DeepSeek đọc ảnh và hiểu câu chia, Grok STT nghe giọng) | Xong. 12/12 ca chữ và 12/12 ca giọng nói đúng với model thật |
| 1 | Công thức tiền theo đặc tả (phí/VAT theo phần ăn, làm tròn 100đ, người trả quán gánh phần lẻ) | Xong, có test theo số liệu đặc tả |
| 2 | Mô hình dữ liệu: nhiều bill, nhiều ảnh, tỷ lệ chia, "bao hết", độ tin cậy món | Xong |
| 3 | Prompt hiểu "bao hết", "không ăn", sửa tên bị nghe sai | Xong (gộp vào bước 2) |
| 4 | Sửa tên nghe sai ở bước ASR | Xong bằng prompt `parse_split`, không cần bước riêng |
| 5 | API JSON cho app (token Bearer, trang chủ, theo dõi, chờ thu/đang nợ) | **Xong** |
| 6 | Nhắc nợ khéo/lầy do AI viết | Xong (còn thiếu "tự nhắc sau 24 giờ", xem dưới) |
| 7 | Trang người được chia | Làm trong app Compose (không cần web nữa); backend đã trả đủ dữ liệu |
| 8 | Bạn bè bằng số điện thoại, "Làm lại kèo này", người chưa dùng app | **Chưa làm** |
| 9 | Tổng kết tháng (Phú bà, Trả muộn nhất, Món ruột) | **Chưa làm** |
| 10 | Deploy HTTPS, thử webhook ngân hàng thật, siết bảo mật | **Chưa làm** |
| - | **App Android Jetpack Compose** | **Chưa bắt đầu**. Backend đã đủ cho các màn chính |

### Backend còn thiếu (theo thứ tự nên làm)
1. **Thông báo đẩy tới điện thoại (FCM)**: cần tài khoản Firebase của nhóm. Hiện app phải gọi `/api/notifications/count` định kỳ. Demo được mà không cần FCM.
2. **Lưu cài đặt người dùng** (tab Tôi): kiểu nhắc mặc định khéo/lầy, các công tắc làm tròn, chia phí theo phần ăn, tự nhắc. `calc.py` đã có tham số `round_to`, chỉ thiếu chỗ lưu và nối vào.
3. **Tự nhắc sau 24 giờ**: cần tiến trình nền chạy định kỳ.
4. **Kết bạn bằng số điện thoại**, mã QR của tôi, thêm người chưa có tài khoản (tên + SĐT, nhận link web `/pay/<token>`).
5. **"Làm lại kèo này"** và **tổng kết tháng** (dữ liệu đã có trong bill, chỉ cần viết phép thống kê).
6. **Bill nhập tay** (không có ảnh): API vẫn đòi ít nhất một ảnh.
7. **Cập nhật tức thì** cho màn theo dõi (SSE hoặc WebSocket); hiện phải gọi lại API mỗi vài giây.
8. Sửa món ở màn 2c chỉ cập nhật `receipt` đã gộp, chưa cập nhật lại từng bill trong `bills`.

## Lời khuyên cho đồng đội

1. **Bảo mật key trước tiên.** Key API từng bị dán vào chat trong lúc phát triển. Mỗi người **tạo key riêng**, `.env` nằm trong `.gitignore`, không gửi qua chat. Ai đã thấy key cũ thì thu hồi key đó trên trang nhà cung cấp.
2. **Dựng app Compose theo thứ tự luồng chính**, đừng làm đủ 16 màn một lúc: đăng nhập (token), Trang chủ, Chụp bill, Kiểm tra món, Chọn người, Nói cách chia, Chốt số tiền, Theo dõi, rồi màn trả tiền của người được chia. Luồng này đã đủ để quay video demo. Tổng kết, nhóm, cài đặt làm sau.
3. **Tách theme** (màu, chữ, bo góc) thành một chỗ để đổi giữa phương án hoạt hình và hiện đại; nhóm chưa chốt phương án nào.
4. **Dùng số liệu kèo Lẩu Thái** (đặc tả mục 6) cho tài khoản demo và video, để ảnh trên slide khớp với app. Số tiền luôn lấy từ backend, đừng tự tính ở app.
5. **Giữ demo ổn định**: bật `DEMO_MODE=1` để có nút "Mô phỏng đã chuyển" (giám khảo không chuyển tiền thật được) và nói rõ điều này trong tài liệu nộp. Tên người ngắn dễ bị nghe sai nên thu âm demo ở nơi yên tĩnh.
6. **Điểm rủi ro cần thử sớm**: (a) QR do app tạo có hiện đúng số tiền và nội dung trên app ngân hàng/MoMo thật không, (b) webhook SePay/Casso (viết theo tài liệu, chưa thử thật), (c) FCM nếu muốn thông báo đẩy. Thiếu thời gian thì ưu tiên (a); (b) có thể thay bằng nút "Đã nhận" xác nhận tay đã có sẵn.
7. **Trước khi nộp**: chạy `python -m pytest -q` (75 test, không cần key) và `python run_batch.py data/cases_text.json` / `data/cases_audio.json` (cần key, tốn rất ít tiền), kiểm tra `logs/tool_calls.jsonl` ghi đủ các lần gọi model.
8. **Cộng tác trên git**: mỗi người một nhánh, không làm trực tiếp trên `main`. Nhánh `Khanh` đang chứa phần backend ở trên; mở Pull Request về `main` để xem và gộp.

## Kiểm thử

```bash
python -m pytest -q                       # 75 test: tính tiền, API, VietQR, đối soát (không cần key)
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
- **Gợi ý tên cho model giọng nói** (`prompt`) có thể không được nhà cung cấp nhận (code tự rơi về không có gợi ý). Tên ngắn như "An" vẫn có thể bị nghe thành "ăn"; bước `parse_split` đã được dặn khớp gần đúng với danh sách thành viên nên các ca thử đều đúng, nhưng vẫn cần thu âm thử ở môi trường ồn.
- **Đăng nhập chưa chặt:** chưa giới hạn số lần đăng nhập sai, chưa giới hạn đăng ký và số bill mỗi người (mỗi bill gọi model bằng key của bạn). Cần làm trước khi mở công khai. Link thanh toán `/pay/<token>` ai có link là mở được.
- **Chưa có nút thêm thành viên vào nhóm có sẵn trên giao diện web** (server đã có `POST /api/groups/{id}/members`). Chưa có thông báo đẩy tới điện thoại (FCM); hộp thư trong app đã có qua `/api/notifications`.
- **Chưa ghi âm trực tiếp trên web.** Hiện chỉ gõ chữ hoặc tải file âm thanh.
- Ảnh hóa đơn và dữ liệu đi qua dịch vụ trung gian của nhà cung cấp model. Dùng dữ liệu giả khi demo và ghi rõ trong tài liệu nộp.

## Việc còn lại (gợi ý cho nhóm)

1. Deploy online (cần ổ đĩa lưu bền, một worker, HTTPS), đặt `COOKIE_SECURE=1`, `DEMO_MODE=1`, `WEBHOOK_SECRET`.
2. Giới hạn chi phí và chống dò mật khẩu (xem giới hạn trên).
3. Thử webhook SePay hoặc Casso thật (dạng dữ liệu trong `app/reconcile.py` mới viết theo tài liệu, chưa thử); kiểm tra ngân hàng nào được hỗ trợ.
4. Quét thử QR do app tạo bằng MoMo và vài app ngân hàng, xem có hiện mã nội dung không; đối chiếu `app/banks.py`.
5. Nút thêm thành viên vào nhóm, ghi âm trực tiếp trên web, thẻ tổng kết "wrapped" (tùy chọn).
6. Tài liệu nộp: PDF hướng dẫn 1 trang kèm tài khoản thử, slide, video, README liệt kê công cụ AI (model gọi qua dịch vụ trung gian, ghi rõ).
