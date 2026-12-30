"""
Tests the reader on pictures it has never seen: `python -m paper_tray.evaluate`. Takes a few minutes.

Clean prints, crooked scans and phone photos of invented sheets go the whole way through Tesseract. About half of
their labels ("Amount payable", "Consignment No.") and all of their company names are absent from the training.
The rules to compare with know every label of the training and take what stands beside it, as a template would.
"""

import json
import re
import unicodedata
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .drawing import draw, scan, snap
from .pages import photo
from .reader import FIELDS, KIND_OF, Reader, candidates, same
from .sheets import LABELS, Sheet, make
from .words import Word

REPORT = Path(__file__).with_name("report.json")
SURE = 0.85
KINDS = ("clean", "scan", "photo")


def _one(job: tuple[int, str]) -> tuple[Sheet, list[Word], str]:
    seed, how = job
    rng = np.random.default_rng(seed)
    sheet = make(rng, test=True)
    picture = draw(sheet, int(rng.choice([150, 200])))
    if how != "clean":
        picture = (scan if how == "scan" else snap)(rng, picture)
    return sheet, photo(picture).words, how


def fold(value: object) -> str:
    """Accents, spaces and full stops do not count: "Kalevi Foods OU" is close enough to pick the supplier."""
    return re.sub(r"\W", "", unicodedata.normalize("NFD", str(value)).encode("ascii", "ignore").decode().lower())


def right(name: str, said: object, truth: object) -> bool:
    return said == truth or (name == "supplier" and said is not None and fold(said) == fold(truth))


def by_rules(words: list[Word]) -> dict[str, object]:
    """The first value beside or under a label that is known."""
    found = candidates(words)
    result: dict[str, object] = dict.fromkeys(FIELDS)
    for name, kind in KIND_OF.items():
        if name == "supplier":
            names = [c for c in found if c.kind == "name"]
            result[name] = max(names, key=lambda c: c.words[0].h).value if names else None
            continue
        known = [x.format(r=15) for key in ((name, "note") if name == "number" else (name,)) for x in LABELS[key][0]]
        pool = [c for c in found if c.kind == kind]
        for beside in (True, False):
            hits = [c for c in pool if any(same(c.left if beside else c.above, k) > 0.9 for k in known)]
            if hits:
                result[name] = (hits[-1] if name in ("net", "tax", "total") else hits[0]).value
                break
    return result


def evaluate(count: int = 450, first: int = 70_000) -> dict:
    reader = Reader()
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(_one, [(first + i, KINDS[i % 3]) for i in range(count)], chunksize=5))
    hits, rules, sure, sure_wrong, asked = Counter[str](), Counter[str](), 0, 0, 0
    by_how, seen, rows, all_rows, alone, alone_wrong = Counter[str](), Counter[str](), 0, 0, 0, 0
    for sheet, words, how in done:
        got, plain = reader.read(words), by_rules(words)
        all_sure, all_right = True, True
        for name in FIELDS:
            truth, found = sheet.truth[name], got.fields[name]
            ok = right(name, found.value, truth)
            hits[name] += ok
            rules[name] += right(name, plain[name], truth)
            by_how[how] += ok
            seen[how] += 1
            asked += 1
            confident = found.value is None or found.sure >= SURE
            if found.value is not None and found.sure >= SURE:
                sure += 1
                sure_wrong += not ok
            all_sure &= confident and not (found.value is None and name in ("supplier", "number", "date"))
            all_right &= ok
        alone += all_sure
        alone_wrong += all_sure and not all_right
        read = Counter((r["quantity"], r.get("amount")) for r in got.rows)
        true = Counter((r["quantity"], r.get("amount")) for r in sheet.rows)
        rows += (read & true).total()
        all_rows += true.total()
    return {
        "sheets": count,
        "fields": {n: {"right": hits[n] / count, "rules": rules[n] / count} for n in FIELDS},
        "right": sum(hits.values()) / asked,
        "rules": sum(rules.values()) / asked,
        "by_picture": {h: by_how[h] / seen[h] for h in KINDS},
        "rows": rows / all_rows,
        "sure": sure / sum(1 for s, _, _ in done for n in FIELDS if s.truth[n] is not None),
        "sure_wrong": sure_wrong / sure,
        "alone": alone / count,
        "alone_wrong": alone_wrong / max(alone, 1),
    }


if __name__ == "__main__":
    report = evaluate()
    REPORT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
