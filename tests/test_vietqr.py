import pytest

from app.vietqr import build_qr_url, strip_accents


def test_url_contains_amount_and_ascii_info():
    url = build_qr_url("VCB", "0123456789", 220590, "Chia bill abc Bình", "Nguyễn Văn A")
    assert url.startswith("https://img.vietqr.io/image/VCB-0123456789-")
    assert "amount=220590" in url
    assert "Binh" in url and "NGUYEN%20VAN%20A" in url


def test_rejects_bad_bank_or_account():
    with pytest.raises(ValueError):
        build_qr_url("V CB", "0123456789", 1, "x")
    with pytest.raises(ValueError):
        build_qr_url("VCB", "abc", 1, "x")


def test_strip_accents():
    assert strip_accents("Đặng Hùng") == "Dang Hung"
