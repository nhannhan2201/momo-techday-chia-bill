"""Đọc bill khó: model trả lời rỗng hoặc bằng chữ, từ điển chữ nước ngoài, câu báo lỗi cho người dùng."""
import json
from types import SimpleNamespace

from src import config, llm, prompts
from src.receipt_terms import TERMS, prompt_block
from src.schemas import Receipt
from app.main import read_error_message

GOOD = '{"items":[{"name":"Lẩu","qty":1,"total":300000}],"vat":0,"service_fee":0,"discount":0,"total":300000}'


class FakeClient:
    """Trả lần lượt các câu trả lời cho trước, nhớ các tin nhắn đã gửi."""

    def __init__(self, replies):
        self.replies, self.sent = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, messages, **kw):
        self.sent.append(messages)
        content = self.replies.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _setup(monkeypatch, tmp_path, replies):
    fake = FakeClient(replies)
    monkeypatch.setattr(llm, "_client", lambda: fake)
    monkeypatch.setattr(config, "BASE_URL", "http://x")
    monkeypatch.setattr(config, "LOG_PATH", str(tmp_path / "log.jsonl"))
    monkeypatch.setattr(config, "FALLBACK_MODELS", [])
    return fake


def test_tra_loi_rong_thi_hoi_lai_kem_loi_nhac(monkeypatch, tmp_path):
    # model nghĩ hết lượt chữ nên phần trả lời rỗng (content None): lần sau nhắc "chỉ trả JSON"
    fake = _setup(monkeypatch, tmp_path, [None, GOOD])
    r = llm._chat_json("read_receipt", "m", [{"role": "user", "content": "đọc"}], {}, Receipt)
    assert r.total == 300000
    assert fake.sent[1][-1]["content"] == prompts.JSON_ONLY_RETRY
    assert len(fake.sent[0]) == 1  # lần đầu không bị thêm gì


def test_hong_ca_hai_lan_thi_log_ghi_cau_tra_loi_goc(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, ["Ảnh mờ quá, mình không đọc được.", "Xin lỗi, vẫn không đọc được."])
    try:
        llm._chat_json("read_receipt", "m", [{"role": "user", "content": "đọc"}], {}, Receipt)
        raise AssertionError("phải báo lỗi")
    except RuntimeError as e:
        assert "không trả về JSON" in str(e)
    row = json.loads((tmp_path / "log.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1])
    assert "Ảnh mờ quá" in row["output"]["raw"][0]


def test_tu_dien_co_du_cac_tieng_va_nam_trong_prompt():
    block = prompt_block()
    for lang in ("Trung", "Nhật", "Hàn", "Thái", "Anh"):
        assert all(lang in langs for _, _, langs in TERMS), lang
    for word in ("合计", "小計", "부가세", "ส่วนลด", "Service Charge", "找零", "お釣り", "9折", "【Giảm giá】"):
        assert word in block, word
    assert block in prompts.OCR_SYSTEM


def test_tu_khong_nam_hai_nhom_mau_thuan():
    # một chữ không được vừa là "giảm giá" vừa là "bỏ qua" hay "tổng", kẻo model lúng túng
    seen: dict[str, str] = {}
    for field, _, langs in TERMS:
        for words in langs.values():
            for w in words.replace("/", ",").replace("·", ",").split(","):
                w = w.split("(")[0].strip()
                if len(w) > 1 and w not in ("VAT", "Tax", "VAT 7%"):
                    assert seen.setdefault(w, field) == field, f"{w}: {seen[w]} / {field}"


def test_cau_bao_loi_de_hieu():
    assert "bận" in read_error_message(RuntimeError("Error code: 503 - Service is temporarily unavailable"))
    msg = read_error_message(RuntimeError("read_receipt lỗi: model không trả về JSON"))
    assert "chưa đọc được bill" in msg and "JSON" not in msg and "Nhập tay" in msg


class DownThenOk(FakeClient):
    """Model "chinh" sập (503), model khác trả lời bình thường."""

    def create(self, model, messages, **kw):
        self.sent.append((model, messages))
        if model == "chinh":
            raise RuntimeError("Error code: 503 - Service is temporarily unavailable or overloaded.")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=GOOD))])


def test_model_chinh_sap_thi_dung_model_du_phong(monkeypatch, tmp_path):
    fake = DownThenOk([])
    monkeypatch.setattr(llm, "_client", lambda: fake)
    monkeypatch.setattr(config, "BASE_URL", "http://x")
    monkeypatch.setattr(config, "LOG_PATH", str(tmp_path / "log.jsonl"))
    monkeypatch.setattr(config, "FALLBACK_MODELS", ["du-phong"])
    r = llm._chat_json("read_receipt", "chinh", [{"role": "user", "content": "đọc"}], {}, Receipt)
    assert r.total == 300000
    assert [m for m, _ in fake.sent] == ["chinh", "du-phong"]  # sập thì không hỏi lại model chính, sang dự phòng ngay
    row = json.loads((tmp_path / "log.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1])
    assert row["model"] == "du-phong" and row["input"]["fallback_from"] == ["chinh"]


def test_model_chinh_tot_thi_khong_dung_du_phong(monkeypatch, tmp_path):
    fake = _setup(monkeypatch, tmp_path, [GOOD])
    monkeypatch.setattr(config, "FALLBACK_MODELS", ["du-phong"])
    llm._chat_json("read_receipt", "chinh", [{"role": "user", "content": "đọc"}], {}, Receipt)
    assert len(fake.sent) == 1


def test_tat_du_phong():
    monkeypatch_models = llm.models_for
    old = config.FALLBACK_MODELS
    try:
        config.FALLBACK_MODELS = []
        assert monkeypatch_models("chinh") == ["chinh"]
        config.FALLBACK_MODELS = ["a", "chinh", "b"]
        assert monkeypatch_models("chinh") == ["chinh", "a", "b"]
    finally:
        config.FALLBACK_MODELS = old
