from tools import normalize_phone


def test_us_formats_all_match():
    expected = "+15125550147"
    for raw in ["(512) 555-0147", "512-555-0147", "5125550147", "1 512 555 0147", "+1 512 555 0147", "+1-512-555-0147"]:
        assert normalize_phone(raw) == expected, raw


def test_international_number_keeps_its_code():
    assert normalize_phone("+92 313 1234567") == "+923131234567"
    assert normalize_phone("0044 20 7946 0958") == "+442079460958"


def test_google_lookup_finds_old_and_new_formats():
    from google_cal import _phone_variants
    variants = _phone_variants("+15125550147")
    assert "5125550147" in variants and "+15125550147" in variants
