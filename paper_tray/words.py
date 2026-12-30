"""Words on a page, and what a word can be: a date, an amount, a code."""

import re
from dataclasses import dataclass
from datetime import date


@dataclass(slots=True)
class Word:
    """Placed in units of the page's width, so that the size of the picture does not matter."""

    text: str
    x: float
    y: float
    w: float
    h: float
    page: int = 0
    sure: float = 1.0

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def middle(self) -> float:
        return self.y + self.h / 2


def lines_of(words: list[Word]) -> list[list[Word]]:
    """Words that stand on one line, from the top down and from left to right."""
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.page, w.middle)):
        for line in reversed(lines[-6:]):
            # Compared with its nearest neighbour, because a photographed line is never quite level.
            last = min(line, key=lambda w: abs(w.x - word.x))
            close = abs(last.middle - word.middle) < 0.6 * max(min(last.h, word.h), 0.006)
            if last.page == word.page and close:
                line.append(word)
                break
        else:
            lines.append([word])
    for line in lines:
        line.sort(key=lambda w: w.x)
    return sorted(lines, key=lambda line: (line[0].page, sum(w.middle for w in line) / len(line)))


MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_ISO = re.compile(r"(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})")
_DAY_FIRST = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](20\d\d|\d\d)")
_NAMED = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[-\s.]*([a-z]{3,9})[-\s.,]*(20\d\d)")
_NAMED_US = re.compile(r"([a-z]{3,9})[\s.]*(\d{1,2})(?:st|nd|rd|th)?[\s,.]+(20\d\d)")


def as_date(text: str) -> date | None:
    """The day comes before the month, unless that cannot be."""
    t = text.strip(" .,:;|").lower()
    try:
        if m := _ISO.fullmatch(t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _DAY_FIRST.fullmatch(t):
            a, b, year = int(m[1]), int(m[2]), int(m[3])
            year += 2000 if year < 100 else 0
            return date(year, a, b) if b > 12 else date(year, b, a)
        if m := _NAMED.fullmatch(t):
            return date(int(m[3]), MONTHS[m[2][:3]], int(m[1]))
        if m := _NAMED_US.fullmatch(t):
            return date(int(m[3]), MONTHS[m[1][:3]], int(m[2]))
    except (ValueError, KeyError):
        return None
    return None


CURRENCIES = {
    "€": "EUR",
    "eur": "EUR",
    "$": "USD",
    "usd": "USD",
    "£": "GBP",
    "gbp": "GBP",
    "tk": "BDT",
    "tk.": "BDT",
    "bdt": "BDT",
    "৳": "BDT",
    "taka": "BDT",
}
_MARKS = re.compile(r"^(?:eur|usd|gbp|bdt|tk\.?|[€$£৳])\s*|\s*(?:eur|usd|gbp|bdt|tk\.?|[€$£৳]|/-)$", re.IGNORECASE)
_AMOUNT = re.compile(r"-?\d{1,3}(?:(?:,\d\d)*[,. '’]\d{3})+(?:[.,]\d{1,2})?|-?\d+(?:[.,]\d{1,3})?")


def as_amount(text: str) -> float | None:
    """1,234.50 and 1.234,50 and 1 234,50 and 1,23,456.00 are all amounts."""
    t = _MARKS.sub("", text.strip(" :;|‘'")).strip(" .,")
    if not t or not _AMOUNT.fullmatch(t):
        return None
    digits = t.replace(" ", "").replace("'", "").replace("’", "")
    cut = max(digits.rfind(","), digits.rfind("."))
    if cut >= 0:
        tail, mark = len(digits) - cut - 1, digits[cut]
        # Three digits after the only kind of mark are thousands. After "0" they are a fraction.
        if tail == 3 and len({c for c in digits if c in ",."}) == 1 and not digits.lstrip("-").startswith("0"):
            digits = digits.replace(mark, "")
        else:
            digits = digits[:cut].replace(",", "").replace(".", "") + "." + digits[cut + 1 :]
    try:
        return float(digits)
    except ValueError:
        return None


def looks_like_money(text: str) -> bool:
    """Cents, or a currency sign before a number of moderate length. "$957383" is a badly read "S957383"."""
    bare = _MARKS.sub("", text.strip(" :;|")).strip(" .,")
    return bool(re.search(r"[.,]\d\d$", bare)) or (bare != text.strip(" :;|") and len(bare) < 5)


_CODE = re.compile(r"[A-Z0-9][A-Z0-9/_.\-]{1,24}", re.IGNORECASE)


def as_code(text: str) -> str | None:
    t = re.sub(r"^no[.:]+(?=\w)", "", text.strip(" :;,.|#()[]"), flags=re.IGNORECASE)
    if re.search(r"[A-Z]l|l[A-Z]", t) and not re.search(r"[a-km-z]", t):
        t = t.replace("l", "I")
    return t if _CODE.fullmatch(t) and sum(c.isdigit() for c in t) >= 2 else None
