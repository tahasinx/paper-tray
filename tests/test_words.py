import pytest

from paper_tray.words import Word, as_amount, as_code, as_date, lines_of, looks_like_money


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1,234.50", 1234.5), ("1.234,50", 1234.5), ("1 234,50", 1234.5), ("1,23,456.00", 123456.0), ("€99", 99), ("Tk 1,250", 1250), ("12.50", 12.5),
        ("0.125", 0.125), ("1.250", 1250), ("7,5", 7.5), ("84,831.93,", 84831.93), ("500/-", 500), ("-12.00", -12), ("12.34.56", None), ("M8x40", None), ("", None), ("abc", None),
    ],
)  # fmt: skip
def test_amounts_of_every_country(text, value):
    assert as_amount(text) == value


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("05/03/2026", "2026-03-05"), ("2026-03-05", "2026-03-05"), ("5 Mar 2026", "2026-03-05"), ("March 5, 2026", "2026-03-05"), ("05.03.26", "2026-03-05"),
        ("03/25/2026", "2026-03-25"), ("5th March 2026", "2026-03-05"), ("05-Mar-2026", "2026-03-05"), ("31/02/2026", None), ("99/99/2026", None), ("Tel 2026", None),
    ],
)  # fmt: skip
def test_dates(text, day):
    found = as_date(text)
    assert (found.isoformat() if found else None) == day


def test_codes_and_money():
    assert as_code("INV-204:") == "INV-204"
    assert as_code("No.DN-31701") == "DN-31701"
    assert as_code("Tl-44483") == "TI-44483"
    assert as_code("box") is None
    # A badly read "S957383" is no money.
    assert not looks_like_money("$957383")
    assert looks_like_money("$95")


def test_lines_are_found_on_a_crooked_page():
    words = [Word(f"{row}.{i}", i / 10, row * 0.03 + i * 0.002, 0.08, 0.012) for row in range(5) for i in range(9)]
    assert [[w.text for w in line] for line in lines_of(words)] == [[f"{row}.{i}" for i in range(9)] for row in range(5)]
