# AI bao? · Trợ lý chia bill (AI nấy trả.)

Luồng: chụp bill → AI đọc món → nói (hoặc gõ) cách chia → code tính tiền từng người → gửi link riêng cho từng người, mỗi link có mã VietQR đúng số tiền → tiền về đúng mã thì tự đánh dấu đã trả (hoặc người nhận bấm "Đã nhận").

```
ảnh ──► Model 1 read_receipt ─┐
                              ├─► Model 2 parse_split ─► calc (code tính tiền) ─► yêu cầu + VietQR
giọng ─► Model 3 transcribe ──┘
```

> **Bản thi vòng loại là web app chạy trên trình duyệt điện thoại** (`web/app/`, giao diện hoạt hình theo mockup, đủ 16 màn của đặc tả). Giám khảo mở link là dùng, không cần cài.
> Đồng đội đọc [Công cụ AI đã dùng](#công-cụ-ai-đã-dùng-đọc-trước-khi-chấm), [Công nghệ sử dụng](#công-nghệ-sử-dụng), [Web app](#web-app-giao-diện-chính), [Deploy](#deploy-cho-giám-khảo-dùng-online), [Tiến độ](#tiến-độ-so-với-kế-hoạch) và [Lời khuyên](#lời-khuyên-cho-đồng-đội) trước.
> Backend dùng chung một API, nên app Android (Jetpack Compose) vẫn làm thêm được sau mà không sửa máy chủ.

AI chỉ **hiểu** (ra JSON, không ra số tiền). `src/calc.py` tính tiền, tổng luôn khớp từng đồng.
Nếu Model 2 có câu hỏi thì bill ở trạng thái `needs_clarification` và **không gửi được yêu cầu** cho đến khi người dùng sửa câu chia.

## Công cụ AI đã dùng (đọc trước khi chấm)

- **Lúc app chạy** (runtime): gọi model AI thật qua dịch vụ trung gian tương thích OpenAI (ViLao, biến `LLM_BASE_URL`). Model đọc ảnh hóa đơn và hiểu câu chia: **Claude Sonnet 5.5**, có model dự phòng **GPT-6.1 Sol** khi model chính sập/quá tải/trả lời hỏng (`LLM_FALLBACK_MODELS`, xem mục [Đọc bill](#đọc-bill-lấy-tổng-in-trên-bill-làm-gốc); cũng chạy tốt với DeepSeek nếu đổi `OCR_MODEL`/`PARSE_MODEL`). Giọng nói thành chữ: Grok STT hoặc ElevenLabs Scribe (xem mục [Giọng nói bằng ElevenLabs](#giọng-nói-bằng-elevenlabs-tùy-chọn)). Mọi lời gọi model được ghi vào `logs/tool_calls.jsonl` (tool, model, thời gian, vào, ra, lỗi) để kiểm tra lại được.
- **Lúc viết code**: nhóm dùng **Claude Code** (trợ lý lập trình của Anthropic) để viết, sửa lỗi và viết test cho phần lớn repo này, dưới sự theo dõi, kiểm tra và quyết định của nhóm ở từng bước (mọi thay đổi đều được người trong nhóm xem qua Pull Request trước khi gộp). Mỗi commit do AI hỗ trợ có dòng `Co-Authored-By: Claude ...`, xem đầy đủ trong lịch sử git (`git log`).

## Công nghệ sử dụng

- **Backend**: Python 3, [FastAPI](https://fastapi.tiangolo.com/) + Uvicorn (API và phục vụ web app), [Pydantic](https://docs.pydantic.dev/) (khuôn dữ liệu, kiểm tra kiểu), SQLite (file, không cần cài máy chủ riêng).
- **AI**: gọi model qua endpoint tương thích OpenAI bằng SDK [`openai`](https://github.com/openai/openai-python); đọc hóa đơn và hiểu câu chia bằng model ảnh+chữ, giọng nói thành chữ bằng Grok STT hoặc ElevenLabs Scribe. Chi tiết ở mục [Công cụ AI đã dùng](#công-cụ-ai-đã-dùng-đọc-trước-khi-chấm).
- **Đọc ảnh mã QR**: OpenCV (`opencv-python-headless`), không dùng AI cho bước này.
- **Frontend (web app)**: HTML/CSS/JavaScript thuần, không framework, không bước build — mở file là chạy. Giao diện tự vẽ bằng CSS (biến màu ở đầu `app.css`), chuyển động bằng CSS/canvas thuần.
- **Deploy**: Docker (`Dockerfile`), cấu hình sẵn cho Render (`render.yaml`).

## Thư viện mã nguồn mở

Python (`requirements.txt`, cài bằng `pip install -r requirements.txt`):

| Thư viện | Việc dùng |
|---|---|
| [`fastapi`](https://pypi.org/project/fastapi/) | Framework API và phục vụ web app |
| [`uvicorn`](https://pypi.org/project/uvicorn/) | Máy chủ ASGI chạy FastAPI |
| [`pydantic`](https://pypi.org/project/pydantic/) | Khuôn dữ liệu, kiểm tra kiểu cho JSON vào/ra |
| [`openai`](https://pypi.org/project/openai/) | SDK gọi model AI qua endpoint tương thích OpenAI |
| [`httpx`](https://pypi.org/project/httpx/) | Gọi HTTP (ElevenLabs, webhook ngân hàng giả lập) |
| [`python-dotenv`](https://pypi.org/project/python-dotenv/) | Đọc file `.env` |
| [`python-multipart`](https://pypi.org/project/python-multipart/) | Nhận file tải lên (ảnh, audio) qua form |
| [`opencv-python-headless`](https://pypi.org/project/opencv-python-headless/) | Đọc và giải mã ảnh QR |
| [`qrcode`](https://pypi.org/project/qrcode/) | Vẽ mã VietQR |
| [`pytest`](https://pypi.org/project/pytest/) | Chạy bộ kiểm thử |

JavaScript (`web/app/vendor/`, tải kèm trong repo, không qua CDN):

| Thư viện | Việc dùng |
|---|---|
| [`html2canvas`](https://html2canvas.hertzen.com/) 1.4.1 | Chụp màn hình tổng kết tháng thành ảnh story để khoe mạng xã hội |

## Tài sản có sẵn

- **Phông chữ** (`web/app/fonts/`, giấy phép OFL, tự lưu trong repo, không gọi Google Fonts lúc chạy): [Baloo 2](https://fonts.google.com/specimen/Baloo+2) (chữ đậm, tiêu đề) và [Be Vietnam Pro](https://fonts.google.com/specimen/Be+Vietnam+Pro) (chữ thường), cả hai có đủ dấu tiếng Việt.
- **Hình ảnh** (`web/app/img/`): logo, icon cài vào màn hình chính (`icon-192.png`, `icon-512.png`), linh vật tờ hóa đơn và các sticker cảm xúc của linh vật (`st-*.png`). *Nhóm tự điền vào đây nếu vẽ tay hay dùng công cụ AI tạo ảnh — nếu dùng AI thì cũng ghi vào mục [Công cụ AI đã dùng](#công-cụ-ai-đã-dùng-đọc-trước-khi-chấm) cho đủ.*
- **Dữ liệu mẫu** (`data/`, `samples/`): bill và ghi âm tự dựng để thử nghiệm, không phải hóa đơn hay giọng nói thật của ai.

## Cài đặt

```bash
conda activate moshimoshi
pip install -r requirements.txt
cp .env.example .env   # điền LLM_API_KEY, LLM_BASE_URL, OCR_MODEL, PARSE_MODEL, ASR_MODEL
```

**Cấu hình đang dùng khi thử** (nhà cung cấp trung gian ViLao, tương thích OpenAI). **Không bao giờ commit `.env` hay dán key vào chat hoặc ảnh chụp màn hình**; mỗi người tự tạo key riêng:

```
LLM_BASE_URL=https://api.vilao.ai/v1
OCR_MODEL=claude-sonnet-5-5   # đọc được ảnh hóa đơn
PARSE_MODEL=claude-sonnet-5-5  # hiểu câu chia, viết lời nhắc nợ
ASR_MODEL=mgr/grok-stt         # giọng nói thành chữ
SEED_DEMO=1        # tạo sẵn tài khoản nhan / nam / khanh (mật khẩu demo123)
DEMO_MODE=1        # bật nút "Giả lập tiền về"
```

Một key ViLao chỉ gọi được những model đã "subscribe" cho key đó (lỗi 403 "Please subscribe to model" là do thiếu). Xem model của key: `GET {LLM_BASE_URL}/models`.

## Chạy web app

```bash
uvicorn app.main:app --reload --port 8000
```

Mở http://localhost:8000 (trên điện thoại cùng wifi: `http://<ip máy>:8000`, chạy thêm `--host 0.0.0.0`).
Trang của từng người trả: `/pay/<token>` (link được tạo sau khi bấm "Gửi yêu cầu").

## Web app (giao diện chính)

Chạy thử trên máy, **không cần key AI** (AI giả lập: đọc bill ra đúng bill Lẩu Thái của đặc tả, nghe ra câu chia mẫu):

```bash
pip install -r requirements.txt
python run_mock_ai.py          # mở http://localhost:8000, đăng nhập nam / demo123
MOCK_DELAY=4 python run_mock_ai.py   # AI giả lập trả lời chậm 4 giây như thật, để xem màn chờ hoặc quay video
```

Chạy thật (cần `.env` có key): `SEED_DEMO=1 DEMO_MODE=1 uvicorn app.main:app --port 8000`.

- **Tài khoản dùng thử: `nam` / `demo123`.** Có sẵn bạn bè, 3 nhóm, kèo Lẩu Thái 29/11 và các kèo tháng 11 đúng số liệu đặc tả mục 6, vài thông báo. Các tài khoản khác trong dữ liệu mẫu: `minh`, `lan`, `huy`, `thao`, `vyvy`, `khoa`, `phuc`, `dat`, `tuananh` (cùng mật khẩu).
- **Tài khoản nhận tiền mặc định của `nam` là tài khoản Vietcombank thật của tác giả (NGUYEN TRUNG NAM).** Quét thử mã QR ở link trả tiền của kèo do Nam tạo, app ngân hàng hiện đúng tên người nhận. Không cần chuyển tiền thật: bấm "Giả lập tiền về" để xem đối soát. Chuyển thật thì tiền về tài khoản này, nhưng tài khoản chưa nối webhook ngân hàng nên trạng thái không tự đổi (Nam bấm "Đã nhận" để xác nhận tay). Tài khoản của các bạn khác trong dữ liệu mẫu (Lan, Minh, Huy) vẫn là số giả. Ổ đĩa tạo từ bản cũ còn số giả của Nam thì app tự đổi lúc khởi động (`use_real_nam_account` trong `app/seed.py`).
- **Máy ảnh và micro trên điện thoại chỉ chạy qua HTTPS** (hoặc `localhost`). Mở `http://<ip máy>:8000` trên điện thoại thì chưa chụp trực tiếp và chưa ghi âm được, nhưng vẫn chọn ảnh bằng nút "Thư viện" và bấm "Gõ chữ" được. Thử đủ trên điện thoại thì deploy, hoặc dùng đường hầm HTTPS như `cloudflared tunnel --url http://localhost:8000`.
- Giao diện cũ (dạng form) vẫn ở `/cu` và `/account`, trang trả tiền cũ ở `/pay-cu/<token>`.
- **Chưa làm (cố ý):** nút mở thẳng app ngân hàng (deeplink VietQR). Người trả lưu ảnh mã QR rồi quét trong app ngân hàng, hoặc bấm "Chép" số tài khoản, số tiền, nội dung.

JavaScript thuần, không cần build. Mỗi màn là một object `{load, view, act}`, nút bấm gọi hàm theo `data-act`.

| File | Nội dung |
|---|---|
| `web/app/index.html` | Khung app một trang, điều hướng bằng `#/...` |
| `web/app/core.js` | Gọi API, điều hướng, thành phần dùng chung: nút, bong bóng trợ lý, thanh điều hướng, bảng trượt |
| `web/app/home.js` | Đăng nhập, Trang chủ, danh sách chờ thu / đang nợ, thông báo |
| `web/app/create.js` | Tạo kèo: chụp bill, kiểm tra ảnh, kiểm tra món, chọn người, nói cách chia (giữ nút để ghi âm), chốt số tiền |
| `web/app/track.js` | Theo dõi thanh toán, tổng kết tháng (xuất ảnh story 9:16 để khoe) |
| `web/app/social.js` | Tab Nhóm (kết bạn bằng số điện thoại hoặc mã QR, lập nhóm, chi tiết nhóm, làm lại kèo), tab Tôi |
| `web/app/pay.html`, `pay.js` | Trang người được chia `/pay/<token>`, không cần đăng nhập. Thêm `?xem=keo` để xem cả kèo (ai trả rồi, ai chưa, bục "Ai trả nhanh nhất?"), dòng của mình có nút "Trả ngay" |
| `web/app/app.css`, `fonts/`, `img/` | Màu, chữ (Baloo 2, Be Vietnam Pro, tự lưu trữ), logo, sticker |
| `web/app/motion.css`, `motion.js` | Chuyển động: linh vật cử động theo tính cách (chạm vào linh vật ở trang chủ để nó nhảy và nói), màn chờ AI soi bill có các bước, khung xương khi tải, chuyển màn theo hướng, thẻ hiện lần lượt, số tiền chạy, pháo giấy khi gửi link, có người trả, tổng kết, nút nhấn có lực, sóng âm theo giọng thật. Chỉ dùng CSS và canvas; điện thoại bật "giảm chuyển động" thì tự tắt |

| Màn trong đặc tả | Đường dẫn |
|---|---|
| Trang chủ, chờ thu, đang nợ | `#/`, `#/cho-thu`, `#/dang-no` |
| Chụp bill, kiểm tra ảnh | `#/keo/moi/chup`, `#/keo/moi/anh` |
| Kiểm tra món, chọn người, nói cách chia, chốt số tiền | `#/keo/<id>/mon`, `.../nguoi`, `.../cach-chia`, `.../chot` |
| Theo dõi thanh toán | `#/keo/<id>/theo-doi` |
| Tổng kết tháng | `#/tong-ket` (chọn tháng, nhóm: `?thang=2026-11&nhom=<id>`) |
| Nhóm, lập nhóm, chi tiết nhóm | `#/nhom`, `#/nhom/moi`, `#/nhom/<id>` |
| Tôi | `#/toi` |
| Kết bạn qua link hoặc mã QR | `#/ket-ban/<tên đăng nhập>` |
| Người được chia | `/pay/<token>` (thêm `?xem=keo`: xem cả kèo) |

## Deploy cho giám khảo dùng online

Cần: **HTTPS** (máy ảnh, micro, cookie bảo mật), **một worker** (giới hạn đăng nhập và tự nhắc chạy trong bộ nhớ), ổ đĩa lưu bền nếu muốn giữ dữ liệu khi máy khởi động lại. Repo có sẵn `Dockerfile` và `render.yaml`.

Cách nhanh trên Render:
1. Vào Render: New > Blueprint > chọn repo và nhánh có `render.yaml`.
2. Điền các biến Render hỏi: `LLM_API_KEY`, `LLM_BASE_URL`, `OCR_MODEL`, `PARSE_MODEL`, `ASR_MODEL`. Key chỉ đặt trên Render, không ghi vào repo.
3. Build xong thì mở `https://<tên>.onrender.com`, đăng nhập `nam` / `demo123`, đi thử một vòng luồng chính bằng điện thoại (chụp bill thật, giữ nút đỏ để nói).

Ghi chú:
- `render.yaml` dùng gói **starter** (không ngủ, có ổ đĩa `/data`). Dùng gói **free** thì xóa khối `disk` và ba biến `BILLS_DB`, `UPLOAD_DIR`, `TOOL_LOG_PATH`: dữ liệu mất mỗi lần máy khởi động lại (dữ liệu mẫu tự tạo lại), máy ngủ sau 15 phút không ai dùng nên lần mở đầu chờ khoảng 1 phút. Trong những ngày chấm nên đặt một dịch vụ ping `/api/health` vài phút một lần.
- Tài khoản dùng thử được nhiều người dùng chung: không đổi được mật khẩu, không rời được nhóm mẫu; ai gõ sai mật khẩu 5 lần chỉ khóa máy của người đó 10 phút. Muốn dữ liệu mẫu về như cũ trước buổi chấm: xóa file `BILLS_DB` rồi khởi động lại.
- Mỗi tài khoản tạo tối đa `MAX_BILLS_PER_DAY` kèo mỗi ngày (mặc định 40, `render.yaml` đặt 150) để giữ chi phí gọi model.
- Nơi khác (VPS, Railway, Fly.io): `docker build -t ai-bao .` rồi `docker run -p 8000:8000 --env-file .env -e BILLS_DB=/data/bills.db -e UPLOAD_DIR=/data/uploads -v "$PWD/data-prod:/data" ai-bao`, đặt sau một reverse proxy có HTTPS.

## Cách tính tiền (khớp đặc tả UI mục 6)

`src/calc.py`, không có AI trong khâu này:
- Chia từng món theo người (đều, hoặc theo **số phần** `weights`, ví dụ "An ăn gấp đôi Bình"; "bao hết" = một người chịu cả món).
- VAT, phí phục vụ, giảm giá chia theo tỷ lệ phần món của từng người (ai ăn nhiều chịu phí nhiều hơn). Kèo nhiều bill: phí và giảm giá của bill nào chỉ chia cho người có món trong bill đó.
- Số tiền hiện cho người dùng luôn là **số cuối cùng** (đã cộng phí, VAT, trừ giảm giá, làm tròn). `details` tách riêng `subtotal` (tiền món), `fees`, `discount`, `rounding`.
- Khi truyền `payer` (người trả quán): mọi người khác **làm tròn đến 100đ**, người trả quán **gánh phần lẻ**, tổng vẫn khớp từng đồng.
- `result.details[tên]` cho từng người: tiền món, phần phí/VAT/làm tròn, và danh sách dòng "món, số phần (ví dụ 1/5), số tiền". Dùng để hiện chip "Lẩu ⅕" ở màn 3 và bảng chi tiết ở màn 6.
- Test bằng đúng số liệu kèo "Lẩu Thái" của đặc tả (Minh 270.600, Huy 412.900, Thảo 169.100, Nam 124.200): `tests/test_calc.py`.

## Kèo gồm nhiều bill, nhiều ảnh

`POST /api/bills` nhận nhiều trường `image` và `bill_of` (số thứ tự bill của từng ảnh, ví dụ `0,0,1` = hai ảnh đầu cùng một bill, ảnh thứ ba là bill thứ hai). Mỗi bill gọi OCR một lần (nhiều ảnh gửi chung, model gộp và không đếm trùng dòng chụp chồng). Bản ghi có `bills` (từng bill) và `receipt` (đã gộp, món đánh số liên tục; đây là nguồn đúng khi hiển thị và sửa). Mỗi món có `confidence` (0 đến 1): dưới 0,7 thì app nên hiện "AI chưa chắc". Thêm trường `title` để đặt tên kèo.

Mỗi món trong `receipt` gộp có `bill` (bill thứ mấy, từ 0) và `receipt.parts` giữ phí/giảm giá của từng bill. Nhờ vậy AI biết món nào thuộc bill nào và hiểu được "Nam trả bill 1, bill 2 trừ Nam chia đều", "bill trà sữa của Khánh", "bill cuối tôi trả". Kèo nhiều bill lưu từ trước khi có trường này được gộp lại tự động lúc chia lại.

## Hiểu câu chia: luật và cách kiểm tra

Kết quả AI (`SplitPlan`) có 4 tầng, máy áp dụng theo thứ tự ưu tiên: `assignments` (món cụ thể) > `bills` (cả một bill) > `rest` ("còn lại", mọi món chưa nhắc) > cả nhóm. AI còn trả `understanding`: một câu nói lại cách hiểu, hiện ở màn "Nói cách chia" để người dùng soát.

- **Người nói** (người trả quán) được gửi cho AI: "tôi, mình, tao, em..." là người này. Trước đây "Nam trả bia, còn lại tôi trả" bị chia đều.
- **Luật soát sau AI** (`src/rules.py`, không dùng AI): câu nhắc bill không có trong kèo; nhắc "bill 2" mà AI không gán gì cho bill 2; câu có chia riêng cho người cụ thể mà AI lại ra "chia đều tất cả". Gặp các trường hợp này app hỏi lại thay vì chia sai.
- **Gợi ý cho model giọng nói**: tên người và tên món được gửi kèm (ElevenLabs `keyterms`).
- **Bộ ca khó** `samples/cases_rules.json` (16 câu: nhiều bill, "còn lại", "tôi", "bin" thay cho "bill", "ăn" thay cho "An"...). Chạy `python run_rules.py` (chỉ gọi model hiểu câu, không đọc ảnh). Với DeepSeek: code cũ đúng 6/16 (sai 4, hỏi lại 6), code mới đúng 48/48 qua 3 lượt chạy. Gặp câu nào app hiểu sai thì thêm vào file này.

## Đọc bill: lấy tổng in trên bill làm gốc

- **Tổng** là đúng số **phải thanh toán** in trên bill ("Tổng thanh toán", "Tổng cộng"...), chép nguyên, không tự chỉnh. **Giảm giá** là các khoản đã trừ để ra số đó: khuyến mại, voucher, giảm thuế theo nghị quyết ("Đã được giảm 48.480 đồng theo NQ204"). Các dòng sau số phải thanh toán như "bớt tiền lẻ", tiền chuyển khoản, tiền thối là chuyện lúc trả tiền, không tính.
- **Số lượng lẻ** cho món cân ký (0,5 hay 2,03 kg) được giữ nguyên, hiện kiểu "×2,03".
- **Luật sau AI** (`src/rules.py`, `reconcile_receipt`, không dùng AI): siêu thị như Emart in giá đã gồm VAT và chỉ ghi thêm dòng "Thuế giá trị gia tăng". Nếu AI cộng VAT (hoặc phí) vào mà lệch tổng in, còn bỏ ra thì khớp đúng, máy tự bỏ ra. Mã thuế "VAT08" và mã vạch dính trong tên món cũng được xóa.
- **Từ điển chữ nước ngoài** (`src/receipt_terms.py`): những chữ hay gặp trên bill quán Trung, Nhật, Hàn, Thái và tiếng Anh (合计, 小計, 부가세, ส่วนลด, Service Charge, 找零, お釣り...), xếp theo loại dòng: tổng, tạm tính, thuế, phí, giảm giá, dòng ghi cách trả tiền (bỏ qua), món tặng, nửa phần. Bảng được chèn vào hướng dẫn đọc bill; gặp chữ mới thì thêm vào đúng nhóm.
- **Model trả lời rỗng hoặc bằng chữ** (ảnh khó, model nghĩ quá lâu): lần thử lại gửi kèm lời nhắc chỉ trả JSON, log ghi lại nguyên câu trả lời hỏng. Người dùng thấy câu báo dễ hiểu (chụp lại rõ hơn, hoặc Nhập tay) thay vì lỗi kỹ thuật.
- **Model dự phòng** (`LLM_FALLBACK_MODELS`, mặc định `claude-sonnet-5-5,gpt-6.1-sol`): model chính sập, quá tải hoặc trả lời hỏng thì tự chuyển sang model dự phòng, cho cả đọc bill, hiểu câu chia và viết lời nhắc. Model chính chạy tốt thì không đổi gì. Log ghi `fallback_from` khi phải dùng dự phòng.
- **Màn kiểm tra món**: tiền món + phí − giảm vẫn lệch tổng in thì hiện cảnh báo với hai nút "Dùng tổng trên bill" (ghi phần chênh vào giảm giá hoặc phí) và "Giữ số mình tính". Máy không tự đoán những kiểu lệch khác vì có thể do AI đọc sót món.
- **Kiểm tra**: `python run_ocr.py 5` đọc lại mọi ảnh trong `data/bills` (cả `data/bills/private`, chỗ để ảnh bill thật, không đưa lên git) và chấm món, số lượng, phí, tên món, tổng, tiền chia. Với DeepSeek, code cũ: bill hải sản sai 3/3 lần, bill Emart và Lotte Mart (giá đã gồm VAT) cộng dư VAT 6/6 lần, 6 ảnh cũ đúng 18/18. Code mới: đúng 45/45 lần cả 9 ảnh (món, số lượng, phí, tên món sạch, tổng, tiền chia; bill hải sản ra đúng số phải thanh toán 8.031.570); 12 ca chia tiền từ đầu đến cuối đúng 12/12. Ảnh Lotte Mart chỉ chụp nửa sau bill: đúng là không cộng VAT và màn kiểm tra báo lệch tổng để người dùng chụp thêm. Với `claude-sonnet-5-5` (model chính đang dùng từ 03/12/2026): đọc 11 ảnh × 2 lần = 22 lượt, đúng phí/tổng in/tên món sạch **22/22**, đúng tiền chia **20/22** (2 lần sai đều từ bill Haidilao, ảnh chụp màn hình quá mờ nên giá vài món sai — app tự phát hiện lệch tổng và báo người dùng, đúng như thiết kế, không tính sai âm thầm), 3–10 giây mỗi bill; 12 ca chia tiền 12/12; 16 câu chia khó × 3 lượt 48/48.

## API (web app và app di động dùng chung)

Đăng nhập: `POST /api/auth/login` hoặc `/auth/register` trả `token`; mọi lời gọi sau gửi header `Authorization: Bearer <token>` (web vẫn dùng cookie). Tài liệu tương tác của FastAPI ở `/docs`.

| Màn trong đặc tả | Endpoint |
|---|---|
| Trang chủ | `GET /api/home` (chờ thu, đang nợ, thông báo chưa đọc, 3 kèo gần đây) |
| Danh sách chờ thu / đang nợ | `GET /api/home/receivable`, `GET /api/home/payable` |
| Tạo kèo một bước (app cũ) | `POST /api/bills` với `group_id`, nhiều ảnh, `text` hoặc `audio` |
| Tạo kèo từng bước (web app) | `POST /api/bills` chỉ gửi ảnh (không ảnh = nhập tay), rồi `PUT /api/bills/{id}/receipt` (sửa món), `PUT …/people` (nhóm, bạn, người chưa dùng app), `POST …/voice` (ghi âm) hoặc `POST …/split` (gõ chữ), `PUT …/payee` (đổi tài khoản nhận), `PATCH /api/bills/{id}` (đổi tên), `DELETE /api/bills/{id}` (bỏ kèo nháp) |
| Chốt, gửi link | `POST /api/bills/{id}/request` |
| Làm lại kèo này | `POST /api/bills/{id}/repeat` (ai có tên trong kèo cũ cũng bấm được, không gọi AI) |
| Tổng kết tháng | `GET /api/recap?month=YYYY-MM&group_id=` |
| Tab Tôi | `GET/PUT /api/me/profile`, `PUT /api/me/settings`, `GET /api/me/qr.png` (mã kết bạn), `POST /api/auth/password` |
| Theo dõi thanh toán | `GET /api/bills/{id}/tracking` (tiến độ, bục "ai trả nhanh nhất", ai còn nợ) |
| Nhắc nợ khéo/lầy | `POST /api/bills/{id}/remind` body `{member?, tone: "khéo"/"lầy"}` (AI viết, mỗi người tối đa 1 lần / 12 giờ) |
| Màn của người được chia | `GET /api/pay/{token}` (chi tiết từng dòng), `GET …/board` (cả kèo, không có phần nhắc nợ), `POST …/agree` (đồng ý phần này), `POST …/paid` (tôi đã chuyển) |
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
| 6 | Nhắc nợ khéo/lầy do AI viết, tự nhắc sau 24 giờ (tắt được theo người và theo nhóm) | Xong |
| 7 | Trang người được chia | **Xong**: web `/pay/<token>`, không cần đăng nhập, chi tiết từng dòng, QR, chép số tài khoản; trả xong xem được cả kèo (`?xem=keo`), lịch sử kèo trong nhóm cũng mở trang này |
| 8 | Bạn bè bằng số điện thoại, mã QR kết bạn, "Làm lại kèo này", người chưa dùng app | **Xong** |
| 9 | Tổng kết tháng (Phú bà, Trả muộn nhất, Món ruột), xuất ảnh story | **Xong** |
| 10 | Deploy HTTPS, thử webhook ngân hàng thật, siết bảo mật | Đã có `Dockerfile`, `render.yaml`, giới hạn đăng nhập sai và số kèo mỗi ngày. **Còn**: deploy thật, thử webhook thật |
| - | **Web app trên điện thoại, giao diện hoạt hình** | **Xong** đủ 16 màn theo đặc tả (nhánh `nam-web-ui`) |
| - | App Android Jetpack Compose | Không cần cho vòng loại vì đã có web app; làm sau được, API dùng chung |

### Còn thiếu (theo thứ tự nên làm)
1. **Deploy thật và chạy thử với key thật trên máy chủ**: chụp bill thật bằng điện thoại, ghi âm ở nơi ồn, chạy lại `run_batch.py`.
2. **Quét QR do app tạo bằng app ngân hàng và MoMo thật**: có hiện đúng số tiền và nội dung không.
3. **Webhook SePay hoặc Casso thật** (hiện có nút "Giả lập tiền về" trong chế độ demo và nút "Đã nhận" xác nhận tay).
4. **Nút mở thẳng app ngân hàng** (deeplink VietQR): tạm bỏ qua theo quyết định của nhóm.
5. **Thông báo đẩy** (FCM hoặc Web Push). Hiện web app tự gọi lại API: trang chủ khi mở, màn theo dõi mỗi 5 giây, trang trả tiền mỗi 6 giây.
6. Cập nhật tức thì bằng SSE hoặc WebSocket thay cho gọi định kỳ.

Đã làm trong đợt này (nhánh `nam-web-ui`): lưu cài đặt người dùng và nối vào cách tính (làm tròn, chia phí theo phần ăn, kiểu nhắc), tự nhắc sau 24 giờ, kết bạn bằng số điện thoại và mã QR, người chưa dùng app (tên + số điện thoại, nhận link), "Làm lại kèo này", tổng kết tháng, kèo nhập tay không cần ảnh, sửa món cập nhật cả từng bill, đổi tài khoản nhận tiền cho từng kèo, đổi tên kèo, bỏ kèo nháp, đổi mật khẩu, giới hạn đăng nhập sai và số kèo mỗi ngày.

## Lời khuyên cho đồng đội

1. **Bảo mật key trước tiên.** Key API từng bị dán vào chat trong lúc phát triển. Mỗi người **tạo key riêng**, `.env` nằm trong `.gitignore`, không gửi qua chat. Ai đã thấy key cũ thì thu hồi key đó trên trang nhà cung cấp.
2. **Quay video demo theo luồng chính** trên web app: Trang chủ, Chụp bill, Kiểm tra món, Chọn người, Nói cách chia, Chốt sổ, Theo dõi, rồi mở link trả tiền trên một điện thoại khác. Tổng kết tháng để cuối cho vui.
3. **Màu và chữ nằm ở đầu `web/app/app.css`** (biến CSS). Nhóm chọn phương án hoạt hình; muốn thử phương án hiện đại thì đổi các biến này.
4. **Dùng số liệu kèo Lẩu Thái** (đặc tả mục 6) cho tài khoản demo và video, để ảnh trên slide khớp với app. Số tiền luôn lấy từ backend, đừng tự tính ở app.
5. **Giữ demo ổn định**: bật `DEMO_MODE=1` để có nút "Giả lập tiền về" (giám khảo không chuyển tiền thật được) và nói rõ điều này trong tài liệu nộp. Tên người ngắn dễ bị nghe sai nên thu âm demo ở nơi yên tĩnh.
6. **Điểm rủi ro cần thử sớm**: (a) QR do app tạo có hiện đúng số tiền và nội dung trên app ngân hàng/MoMo thật không, (b) webhook SePay/Casso (viết theo tài liệu, chưa thử thật), (c) FCM nếu muốn thông báo đẩy. Thiếu thời gian thì ưu tiên (a); (b) có thể thay bằng nút "Đã nhận" xác nhận tay đã có sẵn.
7. **Trước khi nộp**: chạy `python -m pytest -q` (129 test, không cần key), `python run_rules.py` và `python run_batch.py data/cases_text.json` / `data/cases_audio.json` (cần key, tốn rất ít tiền), kiểm tra `logs/tool_calls.jsonl` ghi đủ các lần gọi model.
8. **Cộng tác trên git**: mỗi người một nhánh, không làm trực tiếp trên `main`. Nhánh `Khanh` chứa phần backend; nhánh `nam-web-ui` làm tiếp từ `Khanh` (web app và phần backend còn thiếu). Mở Pull Request để xem và gộp.

## Giọng nói bằng ElevenLabs (tùy chọn)

Điền `ELEVENLABS_API_KEY=` trong `.env` là app dùng ElevenLabs Scribe thay cho `ASR_MODEL` (không cần sửa gì khác). Muốn quay về model cũ: `ASR_PROVIDER=openai`. Tùy chọn: `ELEVENLABS_MODEL` (mặc định `scribe_v3`), `ELEVENLABS_LANGUAGE` (mặc định `vi`), `ELEVENLABS_KEYTERMS=0` để tắt gợi ý tên (gợi ý làm ElevenLabs tính thêm 20% phí). Nếu ElevenLabs từ chối gợi ý, code tự gọi lại không gợi ý. Gọi thẳng `POST https://api.elevenlabs.io/v1/speech-to-text` bằng `httpx`, không thêm thư viện.

So sánh với model cũ trên cùng file ghi âm (cần cả hai key):

```bash
python run_asr_compare.py                       # 6 file trong data/voice
python run_asr_compare.py my_voice/answers.json # bộ ghi âm thật của nhóm (định dạng ghi ở đầu file script)
ELEVEN_MODELS=scribe_v2,scribe_v3 python run_asr_compare.py
```

Bảng cuối có WER (tỉ lệ từ sai), số tên nghe đúng, và quan trọng nhất là số ca **chia ra đúng tiền**. 6 file có sẵn là giọng đọc rõ ràng nên chưa đủ để kết luận: nên ghi thêm vài câu thật trên điện thoại, có tiếng ồn, có tên ngắn (An, Chi) và nói "bill 1, bill 2".

Kết quả ngày 02/12/2026 trên 6 file `data/voice` (hiểu câu chia bằng DeepSeek):

| Model giọng nói | WER | WER bỏ dấu | Tên nghe đúng | Chia đúng tiền | Giây/câu |
|---|---|---|---|---|---|
| Grok STT (cũ) | 3,4% | 1,7% | 21/24 | 6/6 | 5,5 |
| ElevenLabs scribe_v2 + gợi ý tên | 3,2% | 2,6% | 24/24 | 6/6 | 1,8 |
| ElevenLabs scribe_v2 không gợi ý | 5,3% | 2,6% | 20/24 | 6/6 | 1,6 |
| **ElevenLabs scribe_v3 + gợi ý tên** (mặc định) | **1,2%** | **0%** | 23/24 | 6/6 | **1,2** |
| ElevenLabs scribe_v3 không gợi ý | 1,2% | 0% | 23/24 | 6/6 | 1,3 |

Grok nghe "An" thành "ăn", "Bình" thành "mình", "chia" thành "chi"; ElevenLabs có gợi ý tên thì nghe đúng tên gần hết. Lần chạy đầu scribe_v3 có một ca AI hỏi lại ("bốn người ăn: Bình, Chi, Dũng"), đã thêm luật vào prompt nên lần chạy sau đúng cả 6. WER của bản có gợi ý hơi cao hơn vì model chép "trà đào" thành tên đầy đủ trên hóa đơn "Trà đào cam sả" (không ảnh hưởng chia tiền).

## Kiểm thử

```bash
python -m pytest -q                       # 129 test: tính tiền, đọc bill, API, luồng web từng bước, VietQR, đối soát, luật chia (không cần key)
python run_rules.py                       # 16 câu chia khó, chỉ gọi model hiểu câu
python run_ocr.py 5                       # đọc lại mọi ảnh bill mẫu 5 lần, so với data/bills/answers.json
python run_batch.py data/cases_text.json  # 12 ca: ảnh + câu chữ
python run_batch.py data/cases_audio.json # 12 ca: ảnh + giọng nói
```

Mỗi lần gọi model được ghi vào `logs/tool_calls.jsonl` (tool, model, thời gian, vào, ra, lỗi).
Dữ liệu mẫu trong `data/` là dữ liệu tự tạo, không phải hóa đơn thật.

## Chụp ảnh mã QR nhận tiền

Ở bước tạo bill, người dùng chụp ảnh mã QR nhận tiền (của quán hoặc của người trả quán). `app/qrparse.py` đọc ảnh bằng OpenCV (không dùng model AI), kiểm tra mã CRC, tách ngân hàng (BIN), số tài khoản, tên và điền sẵn vào form. Không đọc được thì nhập tay.
Chỉ đọc mã VietQR chuyển tới tài khoản ngân hàng. Cấu trúc đọc theo hiểu biết về chuẩn NAPAS. Đã đối chiếu với mã QR nhận tiền thật của Vietcombank: đọc đúng, và mã app tự dựng trùng từng ký tự kể cả CRC (`tests/test_qr.py`); cần thử thêm với mã QR của ngân hàng khác và ví.

## Tài khoản, bạn bè, nhóm, hộp thư

- Đăng ký, đăng nhập ngay trong web app (mật khẩu băm scrypt, phiên bằng cookie; app di động dùng token Bearer). Kết bạn bằng số điện thoại, tên đăng nhập hoặc mã QR; chỉ thêm vào nhóm được người đã là bạn.
- Kèo chọn cả nhóm hoặc từng bạn, thêm được người chưa dùng app (tên và số điện thoại, nhận link trả tiền). Người tạo kèo là người trả quán và nhận tiền.
- Người tạo bill mới xem và sửa được bill. Mỗi thành viên thấy khoản của mình trong mục "Khoản tôi cần chuyển" ở trang chủ.
- Tài khoản demo: `SEED_DEMO=1 uvicorn app.main:app` hoặc `python -m app.seed` tạo `nhan`, `nam`, `khanh` (mật khẩu `demo123`, đổi bằng `DEMO_PASSWORD`). Khi deploy HTTPS, đặt `COOKIE_SECURE=1`.

## Tài khoản nhận tiền

Mỗi người lưu nhiều tài khoản nhận tiền ở `/account`: chụp ảnh QR (giữ nguyên nội dung QR gốc) hoặc nhập tay (chọn ngân hàng + số tài khoản). Ví MoMo bắt buộc chụp QR. Một tài khoản là mặc định. Khi tạo bill chọn tài khoản đã lưu, hoặc chụp QR/nhập tay riêng cho bill đó. Danh sách chỉ hiện số tài khoản đã che.

## Đối soát (kiểm tra tiền đã về)

Mỗi khoản có mã nội dung 6 ký tự (`code`) và QR đã có sẵn số tiền. Khi ngân hàng báo có tiền vào, `app/reconcile.py` chỉ tính khi **đúng mã và đúng số tiền** (khoản chuyển thành `received`). Mọi trường hợp khác (không có mã, sai số tiền, khoản đã nhận rồi) không tự tính mà vào hàng chờ kèm gợi ý lý do; người nhận gán tay (chỉ khi đúng số tiền) hoặc bỏ qua. Cùng một giao dịch gửi hai lần → bỏ qua lần sau. Bill chỉ "hoàn tất" khi mọi khoản đủ và tổng đã nhận bằng tổng cần thu. Nút "Tôi đã chuyển" của người trả chỉ là lời khai, không tính là tiền. Phần người nhận tự xác nhận được báo riêng với phần khớp từ ngân hàng.

- Webhook: `POST /api/webhook/bank`, bật bằng biến môi trường `WEBHOOK_SECRET`, gửi khóa trong header `Authorization: Apikey <khóa>` (hoặc `Bearer`, hoặc `secure-token`). Hiểu hai dạng JSON giống SePay (một giao dịch) và Casso (`{"data": [...]}`). **Dạng dữ liệu viết theo hiểu biết về tài liệu hai dịch vụ, chưa thử với webhook thật**; ngân hàng nào được hỗ trợ, độ trễ, giá cũng chưa kiểm chứng. Cần địa chỉ HTTPS công khai.
- `DEMO_MODE=1`: bật nút "Giả lập tiền về" ở trang thanh toán, tạo một giao dịch giả đúng số tiền và mã, đi qua đúng đường đối soát (dành cho giám khảo không chuyển tiền thật được). Nhớ nói rõ trong tài liệu nộp.
- Tài khoản không có webhook (như ví MoMo) vẫn dùng được: người nhận bấm "Đã nhận (xác nhận tay)".
- Chỉ khớp theo mã nội dung, không kiểm tra số tài khoản trong giao dịch; nếu người trả sửa hoặc ngân hàng cắt mất mã thì giao dịch vào hàng chờ.

## Giới hạn hiện tại (cần biết)

- **Không giữ hay chuyển tiền.** App chỉ tạo yêu cầu và mã QR; mỗi người tự chuyển bằng app ngân hàng hoặc MoMo của mình. App không tự biết ai đã chuyển: nút "Tôi đã chuyển" chỉ là lời khai, tiền chỉ được tính khi webhook khớp mã và đúng số tiền, hoặc người nhận xác nhận tay.
- **Mã QR từng khoản** được tạo ngay trong app (không gọi dịch vụ ngoài) từ mã QR gốc của người nhận hoặc từ ngân hàng + số tài khoản, kèm số tiền và một mã nội dung 6 ký tự riêng cho từng khoản. Đã quét thử thành công QR con dựng từ mã MoMo, và đối chiếu khớp từng ký tự (kể cả CRC) với mã QR nhận tiền thật của Vietcombank (`tests/test_qr.py`); chưa thử với các ngân hàng khác, và chưa kiểm chứng app ngân hàng có hiện đúng nội dung chuyển khoản hay không.
- **Danh sách mã BIN ngân hàng** trong `app/banks.py` viết theo hiểu biết của mình, chưa đối chiếu danh sách chính thức. Có thể nhập thẳng BIN 6 số.
- **Tài khoản nhận tiền** (mục dưới) chưa có xác minh tự động: mọi tài khoản đang ở mức "người nhận tự xác nhận".
- **Gợi ý tên cho model giọng nói** (`prompt`) có thể không được nhà cung cấp nhận (code tự rơi về không có gợi ý). Tên ngắn như "An" vẫn có thể bị nghe thành "ăn"; bước `parse_split` đã được dặn khớp gần đúng với danh sách thành viên nên các ca thử đều đúng, nhưng vẫn cần thu âm thử ở môi trường ồn.
- **Giới hạn đã có:** gõ sai mật khẩu 5 lần trong 10 phút thì khóa máy đó (30 lần trên mọi máy thì khóa cả tài khoản), mỗi người tối đa `MAX_BILLS_PER_DAY` kèo mỗi ngày. Chưa giới hạn số lần đăng ký. Link thanh toán `/pay/<token>` ai có link là mở được (token ngẫu nhiên khó đoán).
- Chưa có thông báo đẩy tới điện thoại; hộp thông báo trong app đã có qua `/api/notifications`.
- Ghi âm trực tiếp trên web cần HTTPS; định dạng tùy trình duyệt (webm trên Chrome, mp4 trên Safari), máy chủ nhận cả hai.
- Ảnh hóa đơn và dữ liệu đi qua dịch vụ trung gian của nhà cung cấp model. Dùng dữ liệu giả khi demo và ghi rõ trong tài liệu nộp.

## Việc còn lại (gợi ý cho nhóm)

1. Deploy online theo mục [Deploy](#deploy-cho-giám-khảo-dùng-online), đặt `WEBHOOK_SECRET` nếu dùng webhook.
2. Thử webhook SePay hoặc Casso thật (dạng dữ liệu trong `app/reconcile.py` mới viết theo tài liệu, chưa thử); kiểm tra ngân hàng nào được hỗ trợ.
3. Quét thử QR do app tạo bằng MoMo và vài app ngân hàng, xem có hiện mã nội dung không; đối chiếu `app/banks.py`.
4. Tài liệu nộp: PDF hướng dẫn 1 trang kèm link và tài khoản thử (`nam` / `demo123`), slide, video (xem mục [Lời khuyên cho đồng đội](#lời-khuyên-cho-đồng-đội) mục 2). README đã có mục [Công cụ AI đã dùng](#công-cụ-ai-đã-dùng-đọc-trước-khi-chấm). Nói rõ nút "Giả lập tiền về" là chế độ demo.
