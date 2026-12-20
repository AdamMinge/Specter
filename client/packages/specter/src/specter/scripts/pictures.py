"""Pictures of the application beside those a test expects."""
from __future__ import annotations

import io
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError

FOLDER = "pictures"  # of a suite
UPDATE_ENV = "SPECTER_UPDATE_PICTURES"  # "1": pictures are written, not compared
Area = tuple[int, int, int, int]  # x, y, width, height


def path_of(name: str, folder: str) -> Path:
    name = name.removesuffix(".png")
    if not re.fullmatch(r'[^\\/:*?"<>|\x00-\x1f]+', name) or name.startswith(".") or name != name.strip():
        raise ValueError(f"{name!r} cannot be the name of a picture: it becomes a file in the folder '{FOLDER}' of the suite.")
    return Path(folder, FOLDER, f"{name}.png")


def write(path: Path, image: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(image)


@dataclass
class Comparison:
    problem: str = ""  # what is different, in words; "": nothing that counts
    difference: bytes | None = None  # the actual picture, pale, with the pixels that differ in red


def compare(expected: bytes, actual: bytes, tolerance: float = 0.0, ignore: Iterable[Area] = (),
            scale: float = 1.0, color_tolerance: int = 0) -> Comparison:
    """`tolerance` is the share of pixels that may differ. `ignore`: areas in logical pixels, of which one has `scale`
    pixels of the picture in each direction. `color_tolerance`: up to this difference of a colour (0 to 255) a pixel is the same."""
    try:
        with Image.open(io.BytesIO(expected)) as image:
            wanted = image.convert("RGBA")
    except (UnidentifiedImageError, OSError, SyntaxError) as e:  # Pillow raises the last one for a damaged PNG
        return Comparison(f"the expected picture cannot be read: {type(e).__name__}")
    with Image.open(io.BytesIO(actual)) as image:
        found = image.convert("RGBA")
    if wanted.size != found.size:
        return Comparison(f"the picture has {found.width} × {found.height} pixels, the expected one {wanted.width} × "
                          f"{wanted.height}. It may come from a screen with another scale, or the window has another size.")
    channels = ImageChops.difference(wanted, found).split()
    most = channels[0]
    for channel in channels[1:]:
        most = ImageChops.lighter(most, channel)
    mask = most.point([0 if step <= color_tolerance else 255 for step in range(256)])
    for x, y, width, height in ignore:
        box = (max(0, int(x * scale)), max(0, int(y * scale)), min(mask.width, _up((x + width) * scale)),
               min(mask.height, _up((y + height) * scale)))
        if box[0] < box[2] and box[1] < box[3]:
            mask.paste(0, box)
    count, total = mask.histogram()[255], mask.width * mask.height
    if count <= tolerance * total:
        return Comparison()
    share = count / total
    shown = f"{share:.2%}" if share >= 0.0001 else "less than 0.01 %"
    allowed = f", and {tolerance:.2%} may" if tolerance else ""
    far = int(ImageChops.darker(most, mask).getextrema()[1])  # type: ignore[arg-type]
    return Comparison(f"{count} of {total} pixels differ ({shown}){allowed}. No colour is off by more than {far} of 255.", _shown(found, mask))


def _up(value: float) -> int:
    return -int(-value // 1)


def _shown(found: Image.Image, mask: Image.Image) -> bytes:
    pale = ImageOps.colorize(ImageOps.grayscale(found.convert("RGB")), (150, 150, 150), (255, 255, 255))
    result = Image.composite(Image.new("RGB", found.size, (220, 0, 40)), pale, mask)
    out = io.BytesIO()
    result.save(out, "PNG")
    return out.getvalue()
