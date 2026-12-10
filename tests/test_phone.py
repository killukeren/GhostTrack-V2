import pytest

from ghosttrack.modules import phone


def test_valid_indonesian_number():
    info = phone.analyze("+6281234567890")
    assert info["valid"] and info["country_code"] == 62
    assert info["e164"] == "+6281234567890"


def test_local_number_uses_region():
    assert phone.analyze("081234567890", "ID")["e164"] == "+6281234567890"


def test_garbage_raises_clean_error():
    with pytest.raises(phone.PhoneError):
        phone.analyze("abc")
