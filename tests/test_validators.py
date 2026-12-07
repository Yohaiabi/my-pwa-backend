"""Unit tests for the input validation rules (no database needed)."""
import pytest

import validators as v
from validators import ValidationError


def test_email_is_trimmed_and_lowercased():
    assert v.validate_email("  Lifter@Example.COM ") == "lifter@example.com"


@pytest.mark.parametrize("value", [None, "", "   ", 5, "no-at-sign", "a@b", "a b@c.com", "x" * 250 + "@a.com"])
def test_email_rejects_bad_values(value):
    with pytest.raises(ValidationError):
        v.validate_email(value)


def test_password_accepts_letters_and_numbers():
    assert v.validate_password("training123") == "training123"


@pytest.mark.parametrize("value", [None, "", "short1", "onlyletters", "12345678", "a1" * 40])
def test_password_rejects_bad_values(value):
    with pytest.raises(ValidationError):
        v.validate_password(value)


def test_name_collapses_whitespace():
    assert v.validate_name("  Push \t  Day \n") == "Push Day"


@pytest.mark.parametrize("value", [None, "", "   ", 7, "x" * 101])
def test_name_rejects_bad_values(value):
    with pytest.raises(ValidationError):
        v.validate_name(value)


@pytest.mark.parametrize("value, expected", [(None, 0), ("", 0), (4, 4), ("12", 12), (3.0, 3)])
def test_int_accepts(value, expected):
    assert v.validate_int(value, "Sets", 0, 100) == expected


@pytest.mark.parametrize("value", [True, 2.5, "abc", -1, 101, [1]])
def test_int_rejects(value):
    with pytest.raises(ValidationError):
        v.validate_int(value, "Sets", 0, 100)


@pytest.mark.parametrize("value, expected", [(None, 0.0), ("", 0.0), (82.5, 82.5), ("17.5", 17.5), (0, 0.0)])
def test_number_accepts(value, expected):
    assert v.validate_number(value, "Weight", 0, 999.99) == expected


@pytest.mark.parametrize("value", [True, "heavy", -1, 1000, float("nan"), float("inf"), [1]])
def test_number_rejects(value):
    with pytest.raises(ValidationError):
        v.validate_number(value, "Weight", 0, 999.99)


def test_weight_unit():
    assert v.validate_weight_unit("kg") == "kg"
    assert v.validate_weight_unit("lb") == "lb"
    assert v.validate_weight_unit(None) is None
    assert v.validate_weight_unit("") is None
    with pytest.raises(ValidationError):
        v.validate_weight_unit("stone")


def test_url_accepts_http_and_empty():
    assert v.validate_url(" https://youtu.be/abc ") == "https://youtu.be/abc"
    assert v.validate_url(None) == ""
    assert v.validate_url("  ") == ""


@pytest.mark.parametrize("value", ["javascript:alert(1)", "ftp://x.com/a", "youtu.be/abc", 5, "https://a.com/" + "x" * 500])
def test_url_rejects_other_schemes(value):
    with pytest.raises(ValidationError):
        v.validate_url(value)


def test_text():
    assert v.validate_text(None) == ""
    assert v.validate_text("  keep elbows in ") == "keep elbows in"
    with pytest.raises(ValidationError):
        v.validate_text("x" * 2001)
    with pytest.raises(ValidationError):
        v.validate_text(5)


def test_id_list():
    assert v.validate_id_list([3, 1, 2]) == [3, 1, 2]


@pytest.mark.parametrize("value", [None, [], "1,2", [1, 1], [0], [-2], [True], ["1"], [1.5]])
def test_id_list_rejects(value):
    with pytest.raises(ValidationError):
        v.validate_id_list(value)
