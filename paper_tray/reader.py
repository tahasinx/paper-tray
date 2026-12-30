"""
Finds the fields of an invoice or delivery note among its words.

Everything on the page that could be a date, an amount, a code or a name becomes a candidate. A small linear model
scores each one by the words to its left and above it, its place and its size. What it has learned is a table of
numbers in reader.npz. The amounts are then chosen together, because net plus tax has to give the total.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from zlib import crc32

import numpy as np

from .words import CURRENCIES, Word, as_amount, as_code, as_date, lines_of, looks_like_money

FIELDS = ("supplier", "number", "date", "due", "po", "net", "tax", "total")
CLASSES = (*FIELDS, "other")
KIND_OF = {
    "supplier": "name",
    "number": "code",
    "po": "code",
    "date": "date",
    "due": "date",
    "net": "amount",
    "tax": "amount",
    "total": "amount",
}
KINDS = ("name", "code", "date", "amount")
HASHED = 1 << 13
DENSE = 24
WEIGHTS = Path(__file__).with_name("reader.npz")


@dataclass(slots=True)
class Candidate:
    kind: str
    value: str | float
    words: list[Word]
    left: str = ""
    above: str = ""
    gap: float = 1.0
    drop: float = 9.0
    scores: np.ndarray | None = None

    @property
    def box(self) -> list[float]:
        x, y = min(w.x for w in self.words), min(w.y for w in self.words)
        return [round(v, 4) for v in (x, y, max(w.right for w in self.words) - x, max(w.y + w.h for w in self.words) - y)]

    @property
    def raw(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass
class Found:
    value: str | float | None
    sure: float = 0.0
    box: list[float] | None = None
    page: int = 0
    label: str = ""


@dataclass
class Reading:
    kind: str
    fields: dict[str, Found]
    rows: list[dict] = field(default_factory=list)


_TITLE = re.compile(r"tax|sales|commercial|invoice|bill|goods|delivery|dispatch|packing|note|slip|challan")


def _segments(line: list[Word]) -> list[list[Word]]:
    parts = [[line[0]]]
    for a, b in zip(line, line[1:], strict=False):
        if b.x - a.right > 1.3 * max(a.h, b.h):
            parts.append([])
        parts[-1].append(b)
    return parts


def candidates(words: list[Word]) -> list[Candidate]:
    lines = lines_of(words)
    found: list[Candidate] = []
    for number, line in enumerate(lines):
        used: set[int] = set()

        def near(i: int, j: int, line: list[Word] = line) -> bool:
            return all(line[k + 1].x - line[k].right < 0.9 * line[k].h for k in range(i, j - 1))

        spans = [(i, i + n) for n in (4, 3, 2, 1) for i in range(len(line) - n + 1)]
        for kind in ("date", "amount", "code"):
            for i, j in spans:
                if used & set(range(i, j)) or (j - i > 1 and not near(i, j)):
                    continue
                text = " ".join(w.text for w in line[i:j])
                value: str | float | None = None
                if kind == "date":
                    day = as_date(text)
                    value = day.isoformat() if day else None
                elif kind == "amount" and j - i <= 3:
                    value = as_amount(text)
                    # Two numbers side by side are only one amount when the second part is a group of three.
                    if (
                        value is not None
                        and j - i > 1
                        and not re.search(r"^\D*\d{1,3}( \d{3})+[.,]\d\d\D*$|^\D+ ?[\d.,]+$|^[\d.,]+ \D+$", text)
                    ):
                        value = None
                    if value is not None and not looks_like_money(text) and not re.search(r"\d[.,]\d", text):
                        # A bare whole number: more often a code or a quantity.
                        value = None
                elif kind == "code" and j - i == 1:
                    value = as_code(text)
                if value is None:
                    continue
                used |= set(range(i, j))
                found.append(_with_context(Candidate(kind, value, line[i:j]), line, i, lines, number))
        # Names: whole pieces of a line in the upper half.
        for part in _segments(line):
            while len(part) > 1 and _TITLE.fullmatch(part[0].text.lower().strip(" :.")):
                part = part[1:]  # noqa: PLW2901 - "DELIVERY NOTE Rupsha Paper Ltd." on one line
            text = " ".join(w.text for w in part).strip(" |_-~")
            if part[0].page == 0 and part[0].y < 0.62 and re.search(r"[^\W\d]{3}", text) and len(text) <= 60:
                found.append(_with_context(Candidate("name", text, part), line, line.index(part[0]), lines, number))
    return found


def _with_context(c: Candidate, line: list[Word], at: int, lines: list[list[Word]], number: int) -> Candidate:
    first = c.words[0]
    # The label is the last piece before it. What stands further left belongs to another column.
    before = line[max(0, at - 1) : at]
    while before and at - len(before) > 0 and len(before) < 4:
        ahead = line[at - len(before) - 1]
        if before[0].x - ahead.right > 1.1 * max(ahead.h, before[0].h):
            break
        before.insert(0, ahead)
    if before:
        c.left, c.gap = " ".join(w.text for w in before), first.x - before[-1].right
    x, right = first.x, c.words[-1].right
    for other in reversed(lines[max(0, number - 5) : number]):
        if other[0].page != first.page or first.y - other[0].y > 0.075:
            continue
        over = [w for w in other if w.right > x - 0.012 and w.x < right + 0.012]
        if over:
            c.above, c.drop = " ".join(w.text for w in over[:5]), first.y - other[0].y
            break
    return c


def _grams(mark: str, text: str) -> Counter[int]:
    """Pieces of three and four letters, so that "lnvoice" still looks like "invoice"."""
    clean = re.sub(r"[^\w#%]+", " ", re.sub(r"\d", "0", text.lower())).strip()
    grams: Counter[int] = Counter()
    for word in clean.split():
        grams[crc32(f"{mark}={word}".encode()) % HASHED] += 1
        padded = f" {word} "
        for n in (3, 4):
            for i in range(len(padded) - n + 1):
                grams[crc32(f"{mark}{padded[i : i + n]}".encode()) % HASHED] += 1
    return grams


def features(found: list[Candidate]) -> list[tuple[list[int], list[float]]]:
    """For each candidate the numbers of its features and their values."""
    heights = [w.h for c in found for w in c.words] or [0.012]
    usual = float(np.median(heights))
    biggest = max(heights)
    top = max((float(c.value) for c in found if c.kind == "amount"), default=1.0) or 1.0
    bottom = max((c.words[0].y for c in found), default=1.0) or 1.0
    last = max((c.words[0].y for c in found if c.kind == "amount"), default=1.0)
    rows = []
    for c in found:
        # "Total" ten words away says nothing, "Total" next to it says all.
        grams = _grams("l", c.left) if c.gap < 0.45 else Counter()
        final = c.left.split()[-2:] if c.gap < 0.45 else []
        grams.update(_grams("n", " ".join(final)))
        grams.update(_grams("a", c.above))
        raw = c.raw
        if c.kind in ("name", "code"):
            grams.update(_grams("s", raw if c.kind == "name" else re.sub(r"[^\W\d_]", "x", raw)))
        w = c.words[0]
        value = float(c.value) / top if c.kind == "amount" else 0.0
        dense = [
            1.0,
            *(1.0 if c.kind == k else 0.0 for k in KINDS),
            w.x,
            c.words[-1].right,
            w.y / bottom,
            1.0 if w.y < 0.2 else 0.0,
            w.h / usual - 1,
            1.0 if w.h > 0.92 * biggest else 0.0,
            min(c.gap, 0.5) * 2,
            1.0 if not c.left else 0.0,
            1.0 if not c.above else 0.0,
            value,
            1.0 if value > 0.995 else 0.0,
            math.exp(-abs(w.y - last) * 30) if c.kind == "amount" else 0.0,
            len(raw) / 20,
            1.0 if c.kind == "code" and re.search(r"[A-Za-z]", raw) else 0.0,
            1.0 if c.kind == "code" and re.search(r"[-/]", raw) else 0.0,
            1.0 if c.kind == "name" and len(raw.split()) in (2, 3) else 0.0,
            1.0 if c.kind == "name" and raw.isupper() else 0.0,
            1.0 if ":" in raw else 0.0,
            min(c.drop, 0.1) * 10,
        ]
        assert len(dense) == DENSE
        size = math.sqrt(sum(v * v for v in grams.values())) or 1.0
        rows.append(([*grams, *(HASHED + i for i in range(DENSE))], [*(3 * v / size for v in grams.values()), *dense]))
    return rows


class Reader:
    def __init__(self, path: Path = WEIGHTS) -> None:
        self.weights = np.load(path)["weights"].astype(np.float32)  # classes x features

    def scores(self, found: list[Candidate]) -> None:
        """How likely each candidate is to be each field. A date can never be a total."""
        for c, (index, value) in zip(found, features(found), strict=True):
            raw = self.weights[:, index] @ np.asarray(value, dtype=np.float32)
            allowed = np.array([k == "other" or KIND_OF[k] == c.kind for k in CLASSES])
            raw = np.where(allowed, raw, -np.inf)
            raw = np.exp(raw - raw.max())
            c.scores = raw / raw.sum()

    def read(self, words: list[Word], suppliers: list[str] | None = None, hints: dict[str, dict] | None = None) -> Reading:
        """`suppliers` are names already known. `hints` says, by supplier, beside which label people found each field."""
        if not words:
            return Reading("other", {f: Found(None) for f in FIELDS})
        found = candidates(words)
        self.scores(found)
        kind = kind_of(words)
        fields = {f: Found(None) for f in (*FIELDS, "currency")}
        fields["supplier"] = _supplier(found, suppliers or [])
        hint = (hints or {}).get(str(fields["supplier"].value), {})
        fields["number"], fields["po"] = _pair(found, "number", "po", 0.35, hint)
        fields["date"], fields["due"] = _pair(found, "date", "due", 0.45 if kind == "invoice" else 0.0, hint)
        if kind == "invoice":
            fields |= _amounts(found, hint)
            fields["currency"] = _currency(words)
        rows = table(words, kind)
        if kind == "invoice":
            _cross_check(fields, rows)
        return Reading(kind, fields, rows)


def _trust(c: Candidate) -> float:
    return min(w.sure for w in c.words)


def _found(c: Candidate, sure: float) -> Found:
    near = c.left if c.left and c.gap < 0.45 else c.above
    label = " ".join(near.split()[-3:])
    return Found(c.value, round(float(max(0.0, min(1.0, sure))) * (0.4 + 0.6 * _trust(c)), 3), c.box, c.words[0].page, label)


def same(a: str, b: str) -> float:
    return SequenceMatcher(None, plain(a), plain(b)).ratio()


def plain(text: str) -> str:
    return re.sub(r"[\W\d_]+", " ", text.lower()).strip()


def beside(hint: str, c: Candidate) -> bool:
    """Whether this stands at the label that people pointed to. "Customer PO" must not match "Customer No"."""
    wanted, label = plain(hint).split(), plain(_found(c, 1).label).split()
    return len(wanted) == len(label) > 0 and all(
        a == b or (min(len(a), len(b)) > 3 and SequenceMatcher(None, a, b).ratio() > 0.74) for a, b in zip(wanted, label, strict=True)
    )


def _best(found: list[Candidate], name: str, hint: str | None) -> Found:
    k = CLASSES.index(name)
    best: tuple[float, Candidate] | None = None
    rest = 0.0
    for c in found:
        if c.kind != KIND_OF[name]:
            continue
        assert c.scores is not None
        p = float(c.scores[k])
        if hint and beside(hint, c):
            p = max(p, 0.97)
        if best is None or p > best[0]:
            rest, best = best[0] if best else 0.0, (p, c)
        else:
            rest = max(rest, p)
    if best is None or best[0] < (0.12 if name == "supplier" else 0.25):
        return Found(None)
    # Two equally good answers are no good answer.
    return _found(best[1], best[0] * (1 - 0.6 * min(rest / best[0], 1) ** 2))


def _pair(found: list[Candidate], must: str, may: str, often: float, hint: dict[str, str]) -> tuple[Found, Found]:
    """
    Two fields of the same kind, where one candidate can only be one of them. All ways to give them out are weighed
    against each other, so a second good answer lowers the confidence in the first.
    """
    a, b, other = CLASSES.index(must), CLASSES.index(may), CLASSES.index("other")
    pool = [c for c in found if c.kind == KIND_OF[must]]
    odds: dict[tuple[int, int], float] = {}
    for i, c in enumerate(pool):
        assert c.scores is not None
        for name, k in ((must, a), (may, b)):
            odds[i, k] = float(c.scores[k]) / (float(c.scores[other]) + 0.004)
            if name in hint and beside(hint[name], c):
                odds[i, k] = max(odds[i, k], 50_000.0)  # people know better
    ways: list[tuple[float, int | None, int | None]] = []
    for i in (None, *range(len(pool))):
        for j in (None, *range(len(pool))):
            if i is not None and i == j:
                continue
            first = 0.05 if i is None else odds[i, a]
            second = 1 - often if j is None else often * odds[j, b]
            ways.append((first * second, i, j))
    everything = sum(w for w, _, _ in ways)
    results = []
    for place in (1, 2):
        by_value: Counter[str | float | None] = Counter()
        for way in ways:
            chosen = way[place]
            by_value[pool[chosen].value if chosen is not None else None] += way[0] / everything  # type: ignore[index]
        value, sure = by_value.most_common(1)[0]
        if value is None:
            results.append(Found(None))
            continue
        k = a if place == 1 else b
        best = max((i for i, c in enumerate(pool) if c.value == value), key=lambda i: odds[i, k])
        results.append(_found(pool[best], sure))
    return results[0], results[1]


def _supplier(found: list[Candidate], known: list[str]) -> Found:
    names = [c for c in found if c.kind == "name"]
    for c in names:
        assert c.scores is not None
        for name in known:
            # The same words next to "Bill to" are the buyer, so the model has to agree at least a little.
            if same(str(c.value), name) > 0.88 and c.scores[0] > 0.05:
                return Found(name, round(0.98 * (0.4 + 0.6 * _trust(c)), 3), c.box, 0, "")
    return _best(found, "supplier", None)


def _amounts(found: list[Candidate], hint: dict[str, str]) -> dict[str, Found]:
    """The best net, tax and total together. An answer that adds up beats one that only looks likely."""
    n, t, g = (CLASSES.index(f) for f in ("net", "tax", "total"))
    money = [c for c in found if c.kind == "amount"]
    for c in money:
        assert c.scores is not None
        for name, k in (("net", n), ("tax", t), ("total", g)):
            if name in hint and beside(hint[name], c):
                c.scores[k] = max(c.scores[k], 0.97)

    def top(k: int, most: int) -> list[Candidate]:
        return sorted((c for c in money if c.scores is not None and c.scores[k] > 0.004), key=lambda c: -c.scores[k])[:most]  # type: ignore[index]

    # Whatever it is called, the last line of the sums can be the total. The arithmetic below decides.
    lowest = sorted(money, key=lambda c: (-c.words[0].page, -c.words[0].y))[:3]

    def score(c: Candidate, k: int) -> float:
        return max(float(c.scores[k]), 0.003)  # type: ignore[index]

    best: tuple[float, tuple[Candidate, Candidate, Candidate]] | None = None
    for total in {id(c): c for c in top(g, 8) + lowest}.values():
        for net in top(n, 10):
            for tax in top(t, 10):
                if net is total or tax is total or net is tax or not 0 < float(tax.value) < float(net.value):
                    continue
                if abs(float(net.value) + float(tax.value) - float(total.value)) > 0.021:
                    continue
                sum_ = math.log(score(total, g)) + math.log(score(net, n)) + math.log(score(tax, t))
                if best is None or sum_ > best[0]:
                    best = (sum_, (net, tax, total))
    lone = _best(found, "total", hint.get("total"))
    if best and (best[0] > math.log(0.001) or lone.value == best[1][2].value):
        net, tax, total = best[1]
        sure = max(0.96, min(score(total, g), 0.99))
        return {"net": _found(net, sure), "tax": _found(tax, sure), "total": _found(total, sure)}
    fields = {"net": _best(found, "net", hint.get("net")), "tax": _best(found, "tax", hint.get("tax")), "total": lone}
    if fields["net"].value is not None and fields["tax"].value is not None:
        # They were read, but they do not add up. Somebody should look.
        for f in fields.values():
            f.sure = min(f.sure, 0.4)
    return fields


def _currency(words: list[Word]) -> Found:
    votes: Counter[str] = Counter()
    where: dict[str, Word] = {}
    for w in words:
        t = w.text.lower().strip(" :;,()")
        code = CURRENCIES.get(t) or next((c for mark, c in CURRENCIES.items() if len(mark) == 1 and t.startswith(mark)), None)
        code = code or next(
            (c for mark, c in CURRENCIES.items() if len(mark) == 1 and t.endswith(mark) and any(x.isdigit() for x in t)), None
        )
        if code:
            votes[code] += 1
            where.setdefault(code, w)
    if not votes:
        return Found(None)
    code, n = votes.most_common(1)[0]
    w = where[code]
    return Found(code, 0.95 if n == votes.total() else 0.6, [round(v, 4) for v in (w.x, w.y, w.w, w.h)], w.page)


_INVOICE = ("invoice", "bill", "faktura", "receipt")
_NOTE = ("delivery note", "challan", "packing slip", "packing list", "dispatch note", "goods delivery", "consignment note")


def kind_of(words: list[Word]) -> str:
    """The title decides: the largest line that says what this is."""
    best: tuple[float, str] = (0.0, "other")
    for line in lines_of(words):
        if line[0].page > 0 or line[0].y > 0.8:
            continue
        for part in _segments(line):
            text = " ".join(w.text for w in part).lower()
            for kind, names in (("invoice", _INVOICE), ("note", _NOTE)):
                for name in names:
                    if re.search(rf"\b{name}\b", text):
                        size = float(np.median([w.h for w in part])) * (1.6 if len(text) <= len(name) + 11 else 1.0)
                        if size > best[0]:
                            best = (size, kind)
    return best[1]


_HEADS = {
    "text": ("description", "item", "particulars", "product", "goods", "article", "details", "material"),
    # "Qty" is short and has a tail, so it is often misread.
    "quantity": ("qty", "oty", "aty", "ay", "gty", "qy", "q", "quantity", "pcs", "pes", "units", "delivered", "nos"),
    "price": ("rate", "price", "unit price", "unit cost", "price each", "cost"),
    "amount": ("amount", "total", "line total", "value", "sum", "net amount"),
}
_ENDS = re.compile(
    r"\b(sub ?-?total|total|net|vat|tax|gst|grand|balance|amount (due|payable|before)|freight|carriage|delivery charge|paid|goods total|to pay|received|checked by|authori[sz]ed)\b",
    re.IGNORECASE,
)


def _heading(line: list[Word]) -> dict[str, tuple[float, float]]:
    columns: dict[str, tuple[float, float]] = {}
    for part in _segments(line):
        text = re.sub(r"[^a-z ]", "", " ".join(w.text for w in part).lower()).strip()
        for name, heads in _HEADS.items():
            if name not in columns and any(text == h or (len(h) > 3 and SequenceMatcher(None, text, h).ratio() > 0.84) for h in heads):
                columns[name] = (part[0].x, part[-1].right)
                break
    # Narrow tables put the heads so close together that several look like one piece.
    for size in (3, 2, 1):
        for i in range(len(line) - size + 1):
            part = line[i : i + size]
            text = " ".join(re.sub(r"[^a-z]", "", w.text.lower()) for w in part)
            for name, heads in _HEADS.items():
                taken = any(x < part[-1].right and right > part[0].x for x, right in columns.values())
                if name not in columns and not taken and text in heads:
                    columns[name] = (part[0].x, part[-1].right)
    return columns


def _quantities(lines: list[list[Word]], columns: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
    """Without a readable head, the quantities are the whole numbers that stand exactly below each other."""
    rows = []
    for line in lines:
        if _ENDS.search(" ".join(w.text for w in line)):
            break
        rows.append(line)
    limit = min((x for c, (x, _) in columns.items() if c != "text"), default=1.0)
    numbers = [
        w for line in rows for w in line if re.fullmatch(r"\d[\d.,]{0,8}", w.text) and columns["text"][1] + 0.12 < w.x and w.right < limit
    ]
    best = max(([v for v in numbers if abs(v.right - w.right) < 0.012] for w in numbers), key=len, default=[])
    if not rows or len(best) < 0.6 * len(rows):
        return {}
    return {"quantity": (min(w.x for w in best), max(w.right for w in best))}


def table(words: list[Word], kind: str) -> list[dict]:
    """The rows below a line of column heads, until the sums begin."""
    lines = lines_of(words)
    best = max(range(len(lines)), key=lambda i: len(_heading(lines[i])), default=0)
    columns = _heading(lines[best]) if lines else {}
    if len(columns) < (1 if kind == "note" else 2):
        return []
    if "text" not in columns:
        # Misread, but the first head is always what the goods are called.
        first_head = next((p for p in _segments(lines[best]) if not re.fullmatch(r"[#\W]*|no\.?|sl\.?", p[0].text.lower())), None)
        if first_head is None or first_head[0].x > 0.35:
            return []
        columns["text"] = (first_head[0].x, first_head[-1].right)
    if "quantity" not in columns:
        columns |= _quantities(lines[best + 1 :], columns)
    if not {"quantity", "amount"} & set(columns):
        return []
    numbers = [c for c in columns if c != "text"]
    first = min(columns[c][0] for c in numbers)
    text_x = columns["text"][0]
    rows: list[dict] = []
    for line in lines[best + 1 :]:
        plain = " ".join(w.text for w in line)
        if _heading(line).keys() >= {"text", "quantity"}:
            continue
        if _ENDS.search(plain) and (kind != "note" or rows):
            break
        row: dict = {"text": "", "box": None, "page": line[0].page}
        parts: dict[str, list[Word]] = {c: [] for c in numbers}
        name: list[Word] = []
        for w in line:
            if w.right < text_x - 0.004:
                continue
            nearest = min(numbers, key=lambda c, w=w: min(abs(columns[c][1] - w.right), abs(columns[c][0] - w.x)))  # type: ignore[misc]
            away = min(abs(columns[nearest][1] - w.right), abs(columns[nearest][0] - w.x))
            numeric = bool(re.fullmatch(r"[€$£৳]?[\d.,']+[€$£]?", w.text))
            if numeric and away < 0.05 and w.x > text_x + 0.02:
                parts[nearest].append(w)
            elif w.x < first - 0.012 and not (numeric and away < 0.05):
                name.append(w)
        for c in numbers:
            row[c] = as_amount(" ".join(w.text for w in parts[c])) if parts[c] else None
        while len(name) > 1 and re.fullmatch(r"\d{1,2}[.)]?", name[0].text) and name[1].x - name[0].right > 1.2 * name[0].h:
            name.pop(0)  # the number of the row
        row["text"] = " ".join(w.text for w in name).strip(" |")
        if all(row[c] is None for c in numbers):
            # A description that goes on below.
            if rows and name and line[0].y - rows[-1]["box"][1] < 0.05:
                rows[-1]["text"] = f"{rows[-1]['text']} {row['text']}"
            elif rows and line[0].y - rows[-1]["box"][1] > 0.06:
                break
            continue
        x, y = min(w.x for w in line), min(w.y for w in line)
        row["box"] = [round(v, 4) for v in (x, y, max(w.right for w in line) - x, max(w.y + w.h for w in line) - y)]
        row["sure"] = min((w.sure for c in numbers for w in parts[c]), default=0.0)
        rows.append(row)
    return [_complete(r, kind) for r in rows]


def _complete(row: dict, kind: str) -> dict:
    """Quantity times price is the amount, so any one of them can be worked out from the other two."""
    if kind == "note":
        return row
    q, p, a = (row.get(k) for k in ("quantity", "price", "amount"))
    row |= {"quantity": q, "price": p, "amount": a}
    if q and p and a:
        row["sure"] = 0.97 if abs(q * p - a) <= max(0.011, 0.006 * q) else 0.3
    elif q and p:
        row |= {"amount": round(q * p, 2), "sure": 0.5}
    elif q and a:
        row |= {"price": round(a / q, 4), "sure": 0.5}
    elif p and a:
        row |= {"quantity": round(a / p, 3), "sure": 0.6 if abs(a / p - round(a / p)) < 0.002 else 0.3}
    else:
        row["sure"] = 0.2
    return row


def _cross_check(fields: dict[str, Found], rows: list[dict]) -> None:
    """Rows that add up to the net amount prove both."""
    sum_ = round(sum(r["amount"] or 0 for r in rows), 2)
    target = fields["net"] if fields["net"].value is not None else fields["total"]
    if rows and target.value is not None and abs(sum_ - float(target.value)) < 0.011:
        target.sure = max(target.sure, 0.98)
