"""Draws invented sheets, and spoils them the way scanners and phones do. For the demo, the tests and the evaluation."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .sheets import H, Sheet, W

FAMILIES = [
    ("DejaVuSans", "-Bold"),
    ("LiberationSans-Regular", "LiberationSans-Bold"),
    ("LiberationSerif-Regular", "LiberationSerif-Bold"),
    ("DejaVuSans", "-Bold"),
    ("LiberationSans-Regular", "LiberationSans-Bold"),
    ("DejaVuSerif", "-Bold"),
]
FOLDERS = [Path("/usr/share/fonts/truetype"), Path("/usr/share/fonts"), Path("/Library/Fonts"), Path("C:/Windows/Fonts")]


def _font(number: int, bold: bool, size: float) -> ImageFont.FreeTypeFont:
    plain, strong = FAMILIES[number % len(FAMILIES)]
    name = (plain + strong if strong.startswith("-") else strong) if bold else plain
    for folder in FOLDERS:
        for path in folder.rglob(f"{name}.ttf"):
            return ImageFont.truetype(str(path), round(size))
    return ImageFont.load_default(round(size))  # type: ignore[return-value]


_fonts: dict[tuple[int, bool, int], ImageFont.FreeTypeFont] = {}


def draw(
    sheet: Sheet, dpi: int = 200, ink: tuple[int, int, int] = (24, 26, 34), paper: tuple[int, int, int] = (255, 255, 255)
) -> Image.Image:
    scale = dpi / 72
    picture = Image.new("RGB", (round(W * scale), round(H * scale)), paper)
    pen = ImageDraw.Draw(picture)
    for x1, y1, x2, y2 in sheet.rules:
        pen.line([x1 * scale, y1 * scale, x2 * scale, y2 * scale], fill=ink, width=max(1, round(scale * 0.7)))
    for item in sheet.items:
        key = (sheet.font, item.bold, round(item.size * scale))
        font = _fonts.get(key) or _fonts.setdefault(key, _font(*key))
        x = item.x * scale - (pen.textlength(item.text, font=font) if item.right else 0)
        pen.text((x, item.y * scale), item.text, font=font, fill=ink)
    return picture


def scan(rng: np.random.Generator, picture: Image.Image) -> Image.Image:
    """Slightly crooked, grey and grainy."""
    a = np.asarray(picture).astype(np.float32)
    height, width = a.shape[:2]
    turn = cv2.getRotationMatrix2D((width / 2, height / 2), float(rng.uniform(-2.5, 2.5)), 1)
    a = cv2.warpAffine(a, turn, (width, height), borderValue=(250, 250, 250))
    a = cv2.GaussianBlur(a, (0, 0), float(rng.uniform(0.4, 1.1)))
    low = float(rng.uniform(15, 75))
    a = low + a * (float(rng.uniform(225, 250)) - low) / 255 + rng.normal(0, float(rng.uniform(2, 9)), (height, width, 1))
    return _pressed(a, int(rng.integers(45, 85)))


def snap(rng: np.random.Generator, picture: Image.Image) -> Image.Image:
    """A photo from above: the sheet on a dark table, seen at an angle, with a shadow across it."""
    a = np.asarray(picture)
    height, width = a.shape[:2]
    border = round(width * float(rng.uniform(0.05, 0.12)))
    big = (width + 2 * border, height + 2 * border)
    corners = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
    seen = corners + border + rng.uniform(-0.8, 0.8, (4, 2)).astype(np.float32) * border * 0.7
    turn = cv2.getPerspectiveTransform(corners, seen.astype(np.float32))
    table = np.array(rng.uniform(40, 95, 3), np.float32)
    out = cv2.warpPerspective(a.astype(np.float32), turn, big, borderValue=table.tolist(), flags=cv2.INTER_AREA)
    y, x = np.mgrid[0 : big[1], 0 : big[0]].astype(np.float32)
    way = float(rng.uniform(0, 2 * np.pi))
    slope = (np.cos(way) * x / big[0] + np.sin(way) * y / big[1]) * float(rng.uniform(0.1, 0.4))
    light = 0.95 - slope + slope.min()
    edge = np.cos(way + 0.7) * x / big[0] + np.sin(way + 0.7) * y / big[1] - float(rng.uniform(-0.2, 0.6))
    light -= float(rng.uniform(0, 0.28)) / (1 + np.exp(-edge * 25))
    out = cv2.GaussianBlur(out, (0, 0), float(rng.uniform(0.5, 1.3))) * light[..., None]
    out += rng.normal(0, float(rng.uniform(2, 7)), (*out.shape[:2], 1))
    return _pressed(out * np.array([1.0, 0.985, float(rng.uniform(0.86, 1.0))]), int(rng.integers(50, 85)))


def _pressed(a: np.ndarray, quality: int) -> Image.Image:
    _, packed = cv2.imencode(
        ".jpg", cv2.cvtColor(np.clip(a, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality]
    )
    return Image.fromarray(cv2.cvtColor(cv2.imdecode(packed, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB))
