"""Teaches the reader. Run `python -m paper_tray.training` after changing features or sheets; it needs scikit-learn."""

import sys

import numpy as np

from .reader import CLASSES, DENSE, HASHED, KIND_OF, WEIGHTS, candidates, features, same
from .sheets import Sheet, make
from .words import Word

LOOKALIKES = {"0": "O", "O": "0", "1": "l", "l": "1", "I": "l", "5": "S", "S": "5", "8": "B", "o": "0", "e": "c", "i": "l", "m": "rn"}


def spell(rng: np.random.Generator, text: str, noise: float) -> str:
    """What a reader of letters makes of a bad scan. Digits stay, or there would be no right answer to learn from."""
    out = []
    for ch in text:
        if not ch.isdigit() and rng.random() < noise:
            ch = "" if rng.random() < 0.3 else LOOKALIKES.get(ch, ch)  # noqa: PLW2901
        out.append(ch)
    return "".join(out)


def as_words(rng: np.random.Generator, sheet: Sheet, noise: float = 0.0) -> list[Word]:
    words = []
    for item in sheet.items:
        wide = item.size * (0.53 if item.bold else 0.49)
        x = item.x - len(item.text) * wide if item.right else item.x
        for part in item.text.split(" "):
            shown = spell(rng, part, noise) if noise and not any(c.isdigit() for c in part) else part
            if shown and rng.random() >= noise / 3:
                h = item.size * float(rng.uniform(0.72, 1.0))
                words.append(Word(shown, x / 595, item.y / 595 + float(rng.normal(0, 0.0008)), len(part) * wide / 595, h / 595))
            x += (len(part) + 0.6) * wide
    return words


def answers(sheet: Sheet, found: list) -> list[int]:  # type: ignore[type-arg]
    """Which field each candidate is, by its value and by where it stands."""
    result = [CLASSES.index("other")] * len(found)
    for name, kind in KIND_OF.items():
        truth = sheet.truth[name]
        if truth is None:
            continue
        fits = [
            i
            for i, c in enumerate(found)
            if c.kind == kind
            and result[i] == len(CLASSES) - 1
            and (same(str(c.value), str(truth)) > 0.85 if name == "supplier" else c.value == truth)
        ]
        if not fits:
            continue
        if name == "supplier":
            fits = [max(fits, key=lambda i: found[i].words[0].h)]
        if name in ("net", "tax", "total"):
            # A single row can cost as much as the whole invoice. The sums stand below it.
            fits = [max(fits, key=lambda i: found[i].words[0].y)] if name != "net" else fits[-1:]
        if name in ("date", "due"):
            fits = fits[:1]
        for i in fits:
            result[i] = CLASSES.index(name)
    return result


def learn(sheets: int = 6000, C: float = 4) -> np.ndarray:
    from scipy.sparse import csr_matrix
    from sklearn.linear_model import LogisticRegression

    rng = np.random.default_rng(11)
    index, values, ends, y = [], [], [0], []
    for _ in range(sheets):
        sheet = make(rng)
        found = candidates(as_words(rng, sheet, float(rng.choice([0, 0.02, 0.06]))))
        for (i, v), a in zip(features(found), answers(sheet, found), strict=True):
            index += i
            values += v
            ends.append(len(index))
            y.append(a)
    x = csr_matrix((np.array(values, np.float32), np.array(index, np.int32), np.array(ends)), shape=(len(y), HASHED + DENSE))
    print(f"{len(y)} candidates from {sheets} sheets", file=sys.stderr)
    model = LogisticRegression(C=C, max_iter=1500, tol=1e-6, fit_intercept=False)
    model.fit(x, np.array(y))
    print(f"{model.n_iter_[0]} steps", file=sys.stderr)
    return model.coef_ + 0.0


if __name__ == "__main__":
    np.savez_compressed(WEIGHTS, weights=learn().astype(np.float16))
