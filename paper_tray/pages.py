"""From a file to words: opens photos, scans and PDFs, puts the page straight, and has Tesseract read it."""

import csv
import io
import os
import subprocess
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .errors import RuleError
from .words import Word

LONGEST = 2400
MOST_PAGES = 10
LANGUAGES = os.environ.get("OCR_LANGUAGES", "eng")
Image.MAX_IMAGE_PIXELS = 80_000_000


@dataclass
class Page:
    picture: Image.Image  # straightened, as people will see it
    words: list[Word]


def open_file(content: bytes) -> list[Page]:
    if content[:5] == b"%PDF-":
        return _pdf(content)
    try:
        picture = Image.open(io.BytesIO(content))
        if picture.format not in ("JPEG", "PNG", "WEBP", "TIFF"):
            raise RuleError("file.type")
        frames = min(getattr(picture, "n_frames", 1), MOST_PAGES)
        pages = []
        for number in range(frames):
            picture.seek(number)
            pages.append(photo(ImageOps.exif_transpose(picture).convert("RGB"), number))
        return pages
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as e:
        raise RuleError("file.broken") from e


def _pdf(content: bytes) -> list[Page]:
    import pypdfium2

    try:
        pdf = pypdfium2.PdfDocument(content)
    except pypdfium2.PdfiumError as e:
        raise RuleError("file.locked" if "assword" in str(e) else "file.broken") from e
    with pdf:
        if len(pdf) > MOST_PAGES:
            raise RuleError("file.pages", MOST_PAGES)
        pages = []
        for number in range(len(pdf)):
            page = pdf[number]
            picture = page.render(scale=min(200 / 72, LONGEST / max(page.get_size()))).to_pil().convert("RGB")
            words = _printed(page, number)
            # A PDF from a scanner is a picture with no text, or with a few words from the machine itself.
            pages.append(Page(picture, words) if len(words) >= 15 else photo(picture, number))
        return pages


def _printed(page, number: int) -> list[Word]:  # type: ignore[no-untyped-def]
    """A PDF made by a program carries its letters. They are exact, so nothing has to be recognised."""
    width, height = page.get_size()
    text = page.get_textpage()
    words: list[Word] = []
    letters: list[tuple[str, tuple[float, float, float, float]]] = []

    def close() -> None:
        if letters:
            x, y = min(b[0] for _, b in letters), max(b[3] for _, b in letters)
            right, low = max(b[2] for _, b in letters), min(b[1] for _, b in letters)
            words.append(
                Word("".join(c for c, _ in letters), x / width, (height - y) / width, (right - x) / width, (y - low) / width, number)
            )
            letters.clear()

    for i in range(text.count_chars()):
        char = text.get_text_range(i, 1)
        if not char.strip():
            close()
            continue
        box = text.get_charbox(i, loose=True)
        if letters:
            last = letters[-1][1]
            if box[0] - last[2] > 0.28 * max(last[3] - last[1], 4) or abs(box[1] - last[1]) > 6 or box[2] < last[0]:
                close()
        letters.append((char, box))
    close()
    return words


def photo(picture: Image.Image, number: int = 0) -> Page:
    scale = LONGEST / max(picture.size)
    # Small letters read better enlarged, huge photos only take longer.
    if scale < 1 or max(picture.size) < 1700:
        picture = picture.resize([round(s * min(scale, 2.2)) for s in picture.size], Image.Resampling.LANCZOS)  # type: ignore[arg-type]
    color = _flatten(np.asarray(picture))
    words = _recognise(clean(color), number)
    if _strength(words) < 25:
        # Hardly a word: perhaps it lies on its side.
        for turn in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180):
            turned = cv2.rotate(color, turn)
            again = _recognise(clean(turned), number)
            if _strength(again) > 2 * _strength(words) + 5:
                color, words = turned, again
    return Page(Image.fromarray(color), words)


def _strength(words: list[Word]) -> float:
    return sum(w.sure for w in words if len(w.text) > 2)


def _flatten(color: np.ndarray) -> np.ndarray:
    """Finds the sheet on the table and pulls it flat, then turns the lines level."""
    height, width = color.shape[:2]
    small = cv2.resize(color, None, fx=600 / max(height, width), fy=600 / max(height, width), interpolation=cv2.INTER_AREA)
    light = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2HSV)[:, :, 2], (7, 7), 0)
    middle, _ = cv2.threshold(light, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # A shadow can be as dark as the table, so several limits are tried until a proper sheet appears.
    for limit in (middle, middle * 0.85, middle * 0.7, middle * 1.12):
        corners = _sheet(light > limit)
        if corners is not None:
            color = _pull(color, corners * (max(height, width) / 600))
            break
    return _level(color)


def _sheet(paper: np.ndarray) -> np.ndarray | None:
    """Four corners that enclose the bright part closely and have the shape of a sheet seen from above."""
    closed = cv2.morphologyEx(paper.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    shapes, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not shapes:
        return None
    shape = cv2.convexHull(max(shapes, key=cv2.contourArea))
    corners = cv2.approxPolyDP(shape, 0.02 * cv2.arcLength(shape, True), True).reshape(-1, 2).astype(np.float32)
    share = cv2.contourArea(shape) / paper.size
    if len(corners) != 4 or not 0.25 < share < 0.97 or abs(cv2.contourArea(corners) / cv2.contourArea(shape) - 1) > 0.03:
        return None
    sides = [float(np.linalg.norm(corners[i] - corners[(i + 1) % 4])) for i in range(4)]
    even = min(sides[0], sides[2]) / max(sides[0], sides[2]) > 0.85 and min(sides[1], sides[3]) / max(sides[1], sides[3]) > 0.85
    long = max(sides[0] + sides[2], sides[1] + sides[3]) / min(sides[0] + sides[2], sides[1] + sides[3])
    return corners if even and (1.2 < long < 1.65 or 1.9 < long < 2.6) else None


def _pull(color: np.ndarray, corners: np.ndarray) -> np.ndarray:
    sums, gaps = corners.sum(1), corners[:, 0] - corners[:, 1]
    a, b, c, d = corners[sums.argmin()], corners[gaps.argmax()], corners[sums.argmax()], corners[gaps.argmin()]
    width = round(max(np.linalg.norm(b - a), np.linalg.norm(c - d)))
    height = round(max(np.linalg.norm(d - a), np.linalg.norm(c - b)))
    if min(width, height) < 300:
        return color
    target = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
    turn = cv2.getPerspectiveTransform(np.array([a, b, c, d], np.float32), target)
    return cv2.warpPerspective(color, turn, (width, height), flags=cv2.INTER_CUBIC)


def _level(color: np.ndarray) -> np.ndarray:
    """The angle at which the lines of text stand out most from the gaps between them."""
    grey = clean(color)
    small = cv2.resize(grey, None, fx=700 / grey.shape[1], fy=700 / grey.shape[1], interpolation=cv2.INTER_AREA)
    ink = (255 - small).astype(np.float32)
    ink[ink < 90] = 0
    height, width = ink.shape

    def contrast(angle: float) -> float:
        turn = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1)
        rows = cv2.warpAffine(ink, turn, (width, height)).sum(1)
        return float(((rows[1:] - rows[:-1]) ** 2).sum())

    angle = max(np.arange(-7, 7.1, 1), key=contrast)
    angle = max(np.arange(angle - 0.8, angle + 0.81, 0.2), key=contrast)
    if abs(angle) < 0.15:
        return color
    height, width = color.shape[:2]
    turn = cv2.getRotationMatrix2D((width / 2, height / 2), float(angle), 1)
    return cv2.warpAffine(color, turn, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def clean(color: np.ndarray) -> np.ndarray:
    """Even light: every spot is compared with the paper around it, so shadows go and ink stays."""
    grey = cv2.cvtColor(color, cv2.COLOR_RGB2GRAY)
    size = max(31, grey.shape[1] // 25 | 1)
    small = cv2.resize(grey, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    paper = cv2.medianBlur(cv2.dilate(small, np.ones((7, 7), np.uint8)), min(size // 4 | 1, 255))
    paper = cv2.resize(paper, (grey.shape[1], grey.shape[0]), interpolation=cv2.INTER_LINEAR)
    return np.clip(grey.astype(np.float32) / np.maximum(paper, 1) * 255, 0, 255).astype(np.uint8)


def _recognise(grey: np.ndarray, number: int) -> list[Word]:
    """Read twice: once as scattered words, once as a block. The first is better at columns, the second finds lone digits."""
    words = _tesseract(grey, number, "11")
    if not words:
        return words
    for more in _tesseract(grey, number, "6"):
        inside = any(w.x < more.right and more.x < w.right and abs(w.middle - more.middle) < 0.6 * max(w.h, more.h) for w in words)
        if not inside and more.sure > 0.5 and more.h < 3 * float(np.median([w.h for w in words])):
            words.append(more)
    return words


def _tesseract(grey: np.ndarray, number: int, mode: str) -> list[Word]:
    done, picture = cv2.imencode(".png", grey)
    assert done
    command = ["tesseract", "stdin", "stdout", "-l", LANGUAGES, "--psm", mode, "--dpi", "200", "tsv"]
    try:
        reply = subprocess.run(
            command, input=picture.tobytes(), capture_output=True, timeout=120, check=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}
        )
    except FileNotFoundError as e:
        raise RuntimeError("Tesseract is not installed.") from e
    width = grey.shape[1]
    words = []
    for row in csv.DictReader(io.StringIO(reply.stdout.decode()), delimiter="\t", quoting=csv.QUOTE_NONE):
        text, sure = (row["text"] or "").strip(), float(row["conf"])
        if text.strip("|_-—~'\"`.,") and sure > 20:
            x, y, w, h = (int(row[k]) / width for k in ("left", "top", "width", "height"))
            words.append(Word(text, x, y, w, h, number, sure / 100))
    return words
