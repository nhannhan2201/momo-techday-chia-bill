"""Chia theo từng bill, "còn lại", "tôi" là người nói, luật soát kết quả AI, và ElevenLabs (giả lập, không gọi mạng)."""
import httpx
import pytest

from src import config, llm, rules
from src.calc import compute_split
from src.pipeline import merge_receipts
from src.schemas import Assignment, BillRule, Item, Receipt, SplitPlan

M = ["Nam", "Khánh", "Nhân"]
# bill 1: quán lẩu, có phí 10% và VAT; bill 2: quán trà sữa, giảm 30.000
B1 = Receipt(items=[Item(name="Lẩu", total=300000), Item(name="Bia", total=120000)], service_fee=42000, vat=0, total=462000)
B2 = Receipt(items=[Item(name="Trà sữa", total=90000), Item(name="Bánh flan", total=60000)], discount=30000, total=120000)


def kèo():
    return merge_receipts([B1, B2], ["Bill 1", "Bill 2"])


def test_merge_keeps_which_bill_each_item_belongs_to():
    r = kèo()
    assert [it.bill for it in r.items] == [0, 0, 1, 1]
    assert [(p.service_fee, p.discount) for p in r.parts] == [(42000, 0), (0, 30000)]
    assert merge_receipts([B1]).parts == [] and merge_receipts([B1]).items[0].bill is None


def test_nam_pays_bill_1_others_split_bill_2():
    plan = SplitPlan(bills=[BillRule(bill=1, participants=["Nam"]), BillRule(bill=2, participants=["Khánh", "Nhân"])])
    res = compute_split(kèo(), plan, M)
    # phí của bill 1 chỉ Nam chịu, giảm giá của bill 2 chỉ Khánh và Nhân được hưởng
    assert res.per_person == {"Nam": 462000, "Khánh": 60000, "Nhân": 60000}
    assert res.total == 582000 and res.warnings == []
    assert res.details["Nam"].fees == 42000 and res.details["Nam"].discount == 0
    assert res.details["Khánh"].discount == 15000 and res.details["Khánh"].subtotal == 75000
    assert {line.bill for line in res.details["Nam"].lines} == {0}


def test_item_rule_beats_bill_rule_and_rest():
    plan = SplitPlan(
        assignments=[Assignment(index=1, participants=["Khánh"])],  # bia (bill 1) Khánh bao
        bills=[BillRule(bill=1, participants=["Nam"])],
        rest=["Nhân"],  # mọi món chưa nhắc (bill 2) Nhân trả
    )
    res = compute_split(kèo(), plan, M)
    assert res.details["Khánh"].subtotal == 120000
    assert res.details["Nam"].subtotal == 300000
    assert res.details["Nhân"].subtotal == 150000
    assert sum(res.per_person.values()) == 582000


def test_nam_pays_beer_rest_paid_by_speaker():
    """"Nam trả bia, còn lại tôi trả" (tôi = Nhân): không được chia đều."""
    plan = SplitPlan(assignments=[Assignment(index=1, participants=["Nam"])], rest=["Nhân"])
    res = compute_split(B1, plan, M)
    assert res.per_person == {"Nam": 132000, "Khánh": 0, "Nhân": 330000}


def test_final_amount_is_after_discount_and_detail_adds_up():
    res = compute_split(B2, SplitPlan(), M, payer="Nhân")
    assert sum(res.per_person.values()) == 120000  # tiền cuối = sau giảm giá
    for m, d in res.details.items():
        assert d.subtotal + d.fees - d.discount + d.rounding == res.per_person[m]
        assert d.extras == d.fees - d.discount + d.rounding


def test_fees_split_equally_only_among_people_who_ate_from_that_bill():
    plan = SplitPlan(bills=[BillRule(bill=1, participants=["Nam", "Khánh"]), BillRule(bill=2, participants=["Nhân"])])
    res = compute_split(kèo(), plan, M, extras_by_share=False)
    assert res.details["Nhân"].fees == 0 and res.details["Nam"].fees == 21000


def test_rule_for_missing_bill_is_ignored_with_warning():
    res = compute_split(kèo(), SplitPlan(bills=[BillRule(bill=3, participants=["Nam"])]), M)
    assert any("bill 3" in w for w in res.warnings) and sum(res.per_person.values()) == 582000


# ---- luật soát kết quả AI ----

def test_bill_mentions():
    assert rules.bill_mentions("Nam trả bill 1, bin hai thì chia đều", 2) == {1, 2}
    assert rules.bill_mentions("bill đầu Nam trả, bill cuối chia đều", 3) == {1, 3}
    assert rules.bill_mentions("Nam trả bia", 2) == set()  # "bia" không phải "bill"


def test_check_plan_asks_when_bill_does_not_exist():
    plan = rules.check_plan(SplitPlan(), "Nam trả bill 3", kèo(), M, speaker="Nhân")
    assert plan.questions and "2 bill" in plan.questions[0]


def test_check_plan_asks_when_bill_mentioned_but_not_used():
    plan = SplitPlan(assignments=[Assignment(index=0, participants=["Nam"])])
    out = rules.check_plan(plan, "Nam trả lẩu, bill 2 thì Khánh bao", kèo(), M, speaker="Nhân")
    assert any("Bill 2" in q for q in out.questions)


def test_check_plan_khong_hoi_khi_bill_chia_deu():
    # "bill 1 chia đều" = cả nhóm chia, AI để trống luật cho bill 1 là đúng, không hỏi lại
    plan = SplitPlan(assignments=[Assignment(index=0, participants=["Nam"])])
    out = rules.check_plan(plan, "Nam trả lẩu, bill 2 chia đều", kèo(), M, speaker="Nhân")
    assert out.questions == []
    out = rules.check_plan(plan, "Nam trả lẩu, bill 2 chia đều cho Khánh với Nhân", kèo(), M, speaker="Nhân")
    assert any("Bill 2" in q for q in out.questions)  # chia đều cho vài người mà AI bỏ trống thì vẫn hỏi


def test_check_plan_asks_when_ai_returns_equal_split_for_specific_sentence():
    out = rules.check_plan(SplitPlan(), "Nam trả bia, còn lại tôi trả", B1, M, speaker="Nhân")
    assert out.questions
    # câu chia đều thật thì không hỏi
    assert rules.check_plan(SplitPlan(), "chia đều", B1, M, speaker="Nhân").questions == []
    assert rules.check_plan(SplitPlan(), "chia đều cho Nam, Khánh với Nhân", B1, M).questions == []
    # AI đã gán đúng thì không hỏi
    good = SplitPlan(assignments=[Assignment(index=1, participants=["Nam"])], rest=["Nhân"])
    assert rules.check_plan(good, "Nam trả bia, còn lại tôi trả", B1, M, speaker="Nhân").questions == []


def test_parse_payload_tells_ai_bills_and_speaker():
    p = llm.parse_payload("Nam trả bill 1", kèo(), M, speaker="Nhân")
    assert p["speaker"] == "Nhân" and [it["bill"] for it in p["items"]] == [1, 1, 2, 2]
    assert [b["items"] for b in p["bills"]] == [[0, 1], [2, 3]]
    single = llm.parse_payload("chia đều", B1, M)
    assert "bills" not in single and "bill" not in single["items"][0] and "speaker" not in single


def test_plan_schema_accepts_ai_output():
    plan = SplitPlan.model_validate({
        "understanding": "Bill 1 Nam trả", "assignments": [],
        "bills": [{"bill": "1", "participants": ["Nam"], "weights": {"Nam": "2", "X": 0}}], "rest": ["Nhân"], "questions": [],
    })
    assert plan.bills[0].bill == 1 and plan.bills[0].weights == {"Nam": 2} and plan.rest == ["Nhân"]


# ---- ElevenLabs ----

def test_asr_terms():
    t = rules.asr_terms(["Nam (@nam)", "Lan (khách)", "Nam"], B1)
    assert t[:4] == ["Nam", "Lan", "Lẩu", "Bia"] and "bill" in t
    assert rules.clean_terms(["a <b> [c]", "một hai ba bốn năm sáu bảy"]) [:2] == ["a b c", "một hai ba bốn năm"]


@pytest.fixture
def eleven(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setattr(config, "ASR_PROVIDER", "")
    monkeypatch.setattr(config, "LOG_PATH", str(tmp_path / "log.jsonl"))
    audio = tmp_path / "a.webm"
    audio.write_bytes(b"fake audio")
    calls = []

    def fake_post(url, headers, data, files, timeout):
        calls.append(dict(data))
        if "keyterms" in data and calls and len(calls) == 1 and getattr(fake_post, "reject_terms", False):
            return httpx.Response(400, json={"detail": "keyterms not allowed"})
        assert url == llm.ELEVENLABS_URL and headers == {"xi-api-key": "test-key"}
        return httpx.Response(200, json={"text": " Nam trả bia "})

    monkeypatch.setattr(httpx, "post", fake_post)
    return audio, calls, fake_post


def test_elevenlabs_is_used_when_key_is_set(eleven):
    audio, calls, _ = eleven
    assert llm.asr_provider() == "elevenlabs"
    assert llm.transcribe(str(audio), ["Nam", "Khánh"], terms=["Bia Tiger"]) == "Nam trả bia"
    assert calls[0]["model_id"] == config.ELEVENLABS_MODEL and calls[0]["language_code"] == "vi"
    assert calls[0]["keyterms"][:3] == ["Nam", "Khánh", "Bia Tiger"]


def test_elevenlabs_retries_without_keyterms(eleven):
    audio, calls, fake_post = eleven
    fake_post.reject_terms = True
    assert llm.transcribe(str(audio), ["Nam"]) == "Nam trả bia"
    assert "keyterms" in calls[0] and "keyterms" not in calls[1]


def test_provider_can_be_forced_back(monkeypatch):
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "x")
    monkeypatch.setattr(config, "ASR_PROVIDER", "openai")
    assert llm.asr_provider() == "openai"
    monkeypatch.setattr(config, "ASR_PROVIDER", "")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    assert llm.asr_provider() == "openai"


def test_old_multi_bill_kèo_is_rebuilt_with_bill_tags(tmp_path, monkeypatch):
    """Kèo nhiều bill lưu trước khi có Item.bill: lúc chia lại thì gộp lại từ từng bill để AI biết món nào thuộc bill nào."""
    monkeypatch.setenv("BILLS_DB", str(tmp_path / "b.db"))
    from app import main

    old_merged = Receipt(items=B1.items + B2.items, service_fee=42000, discount=30000, total=582000)
    bill = {"bills": [{"name": "Bill 1", "receipt": B1.model_dump()}, {"name": "Quán trà", "receipt": B2.model_dump()}],
            "receipt": old_merged.model_dump()}
    r = main._receipt_of(bill)
    assert [it.bill for it in r.items] == [0, 0, 1, 1] and r.parts[1].name == "Quán trà"
    assert bill["receipt"]["items"][2]["bill"] == 1
    # món đã sửa khác với từng bill thì giữ nguyên bản gộp, không đoán
    edited = {**bill, "receipt": Receipt(items=[Item(name="Món khác", total=1)]).model_dump()}
    assert main._receipt_of(edited).items[0].bill is None
