"""Pictures of the fake widgets, drawn well enough to recognise them."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from specter_fake.items import COLUMN_WIDTH, bounds, header, row_at, shown
from specter_fake.model import FakeObject

FONT = ImageFont.load_default(13)
SMALL = ImageFont.load_default(12)
INK, MUTED, LINE, PAPER, WINDOW, ACCENT = "#1f2430", "#8a90a0", "#b9bfcc", "#ffffff", "#eef0f4", "#3b6fe0"


def picture(obj: FakeObject, part: tuple[int, int, int, int] | None = None) -> bytes:
    """The object and what is inside it as PNG; empty for what cannot be seen (as the server sends it). `part`: only
    this of it (x, y, width, height)."""
    _, _, width, height = obj.rect()
    if not obj.is_widget or not obj.get("visible") or width <= 0 or height <= 0:
        return b""
    image = Image.new("RGB", (width, height), WINDOW)
    _draw(ImageDraw.Draw(image), obj, 0, 0)
    if part is not None:
        image = image.crop((part[0], part[1], part[0] + part[2], part[1] + part[3]))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def _draw(d: ImageDraw.ImageDraw, obj: FakeObject, x: int, y: int) -> None:
    _, _, width, height = obj.rect()
    box = (x, y, x + width - 1, y + height - 1)
    p = obj.properties
    ink = INK if obj.get("enabled") else MUTED

    def text(value: object, dx: int = 8, fill: str = ink) -> None:
        d.text((x + dx, y + height / 2), str(value), fill=fill, font=FONT, anchor="lm")

    if obj.kind == "QLabel":
        text(p["text"], 0)
    elif obj.kind == "QPushButton":
        d.rounded_rectangle(box, 5, fill="#f9fafc", outline=LINE)
        d.text((x + width / 2, y + height / 2), p["text"], fill=ink, font=FONT, anchor="mm")
    elif obj.kind == "QCheckBox":
        square = (x, y + height // 2 - 7, x + 14, y + height // 2 + 7)
        d.rounded_rectangle(square, 3, fill=ACCENT if p["checked"] else PAPER, outline=LINE)
        if p["checked"]:
            d.line([(x + 3, y + height // 2), (x + 6, y + height // 2 + 3), (x + 11, y + height // 2 - 4)], fill=PAPER, width=2)
        text(p["text"], 22)
    elif obj.kind in ("QLineEdit", "QPlainTextEdit"):
        d.rounded_rectangle(box, 4, fill=PAPER if obj.get("enabled") else WINDOW, outline=LINE)
        value = p.get("text", p.get("plainText"))
        if obj.kind == "QPlainTextEdit":
            d.multiline_text((x + 8, y + 6), value or p["placeholderText"], fill=ink if value else MUTED, font=FONT)
        else:
            text(value or p["placeholderText"], 8, ink if value else MUTED)
    elif obj.kind in ("QSpinBox", "QComboBox", "QDateEdit"):
        d.rounded_rectangle(box, 4, fill=PAPER, outline=LINE)
        text(p["date"]["iso"] if obj.kind == "QDateEdit" else p.get("value", p.get("currentText")))
        d.polygon([(x + width - 18, y + height // 2 - 2), (x + width - 8, y + height // 2 - 2), (x + width - 13, y + height // 2 + 4)], fill=MUTED)
    elif obj.kind == "ColorSwatch":
        d.rounded_rectangle(box, 6, fill="#" + p["color"]["rgba"][-6:], outline=LINE)
    elif obj.kind == "QTableWidget":
        d.rectangle(box, fill=PAPER, outline=LINE)
        for column, title in enumerate(("Name", "Age", "Role")):
            d.text((x + 8 + column * 80, y + 12), title, fill=MUTED, font=SMALL, anchor="lm")
        d.line([(x, y + 24), (x + width, y + 24)], fill=LINE)
        for row, cells in enumerate(obj.items[:14]):
            if (row,) in obj.selection:
                d.rectangle((x + 1, y + 25 + row * 22, x + width - 2, y + 46 + row * 22), fill="#dbe6ff")
            for column, cell in enumerate(cells):
                d.text((x + 8 + column * 80, y + 36 + row * 22), cell[:12], fill=INK, font=SMALL, anchor="lm")
    elif obj.kind in ("QListWidget", "QTreeWidget"):
        d.rectangle(box, fill=PAPER, outline=LINE)
        for column, title in enumerate(header(obj)):
            d.text((x + 8 + column * COLUMN_WIDTH, y + 12), title, fill=MUTED, font=SMALL, anchor="lm")
        for way in shown(obj):
            if (place := bounds(obj, way, 0)) is None:
                break
            top, entry = y + place[1], row_at(obj, way)
            if way in obj.selection:
                d.rectangle((x + 1, top, x + width - 2, top + place[3] - 1), fill="#dbe6ff")
            mark = "" if not entry.children else "- " if entry.expanded else "+ "
            check = "" if entry.checked is None else "[x] " if entry.checked else "[ ] "
            d.text((x + 8 + 14 * (len(way) - 1), top + 11), mark + check + entry.texts[0], fill=INK, font=SMALL, anchor="lm")
            for more in entry.texts[1:]:
                d.text((x + width - 8, top + 11), more, fill=MUTED, font=SMALL, anchor="rm")
    elif obj.kind == "QMenuBar":
        d.rectangle(box, fill="#f9fafc")
        for i, menu in enumerate(c for c in obj.children if c.kind == "QMenu"):
            text(menu.properties["title"], 12 + i * 60)
    elif obj.kind == "QStatusBar":
        d.line([(x, y), (x + width, y)], fill=LINE)
    elif obj.kind == "QDialog":
        d.rounded_rectangle(box, 8, fill="#f9fafc", outline=MUTED)
    for child in obj.children:
        if child.is_widget and child.get("visible") and child.kind != "QDialog":  # a window of its own
            cx, cy, _, _ = child.rect()
            _draw(d, child, x + cx, y + cy)
