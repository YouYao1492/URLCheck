import pytest

from core.sheets import column_to_letter, quote_sheet


@pytest.mark.parametrize("n,expected", [(1, "A"), (2, "B"), (26, "Z"), (27, "AA"), (52, "AZ"), (53, "BA"), (702, "ZZ"), (703, "AAA")])
def test_column_to_letter(n, expected):
    assert column_to_letter(n) == expected


def test_column_to_letter_rejects_zero():
    with pytest.raises(ValueError):
        column_to_letter(0)


def test_quote_sheet():
    assert quote_sheet("白名單") == "'白名單'"
    assert quote_sheet("Bob's list") == "'Bob''s list'"
