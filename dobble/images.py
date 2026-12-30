"""Turn an uploaded file into a clean, trimmed WebP that fits a round symbol."""

import hashlib
import io
from dataclasses import dataclass
from math import hypot

from PIL import Image, ImageOps

FORMATS = ("PNG", "JPEG", "WEBP", "GIF")
MAX_PIXELS = 60_000_000  # a 48 MP phone photo fits
MAX_SIDE = 1024  # plenty for a symbol printed at 300 dpi
MAX_BACK_SIDE = 2400  # a back fills the whole card: 20 cm at 300 dpi


class ImageError(ValueError):
    """The upload cannot be used; the message is shown to the user."""


@dataclass(frozen=True)
class Processed:
    id: str
    webp: bytes
    width: int
    height: int
    reach: float  # px from the center to the farthest visible pixel


def process_image(data: bytes, max_side: int = MAX_SIDE) -> Processed:
    try:
        image = Image.open(io.BytesIO(data), formats=FORMATS)
        if image.width * image.height > MAX_PIXELS:
            raise ImageError("the image has too many pixels (60 megapixels at most)")
        # A CMYK profile would be wrong once converted to RGB.
        profile = image.info.get("icc_profile") if image.mode in ("RGB", "RGBA", "P") else None
        if image.mode == "P":
            image = image.convert("RGBA")
        image.thumbnail((max_side * 2, max_side * 2))
        image = ImageOps.exif_transpose(image).convert("RGBA")
    except ImageError:
        raise
    except Exception as error:  # Pillow raises many types on corrupt files
        raise ImageError("not a readable PNG, JPEG, WebP or GIF image") from error

    box = _visible(image).getbbox()
    if box is None:
        raise ImageError("the image is completely transparent")
    image = image.crop(box)
    image.thumbnail((max_side, max_side))

    # Hashing pixels, not the file, spots the same picture saved twice.
    digest = hashlib.sha256(repr(image.size).encode() + image.tobytes()).hexdigest()
    out = io.BytesIO()
    image.save(out, "WEBP", quality=90, icc_profile=profile)
    return Processed(digest[:32], out.getvalue(), *image.size, _reach(image))


def _visible(image: Image.Image) -> Image.Image:
    """Mask of pixels that aren't (nearly) transparent."""
    return image.getchannel("A").point(lambda alpha: 255 if alpha > 16 else 0)


def _reach(image: Image.Image) -> float:
    """A round sticker reaches only its edge, while a photo reaches its corners."""
    mask = _visible(image)
    width, height = image.size
    reach = 0.0
    for y in range(height):
        row = mask.crop((0, y, width, y + 1)).getbbox()
        if row:
            dx = max(width / 2 - row[0], row[2] - width / 2)
            dy = max(height / 2 - y, y + 1 - height / 2)
            reach = max(reach, hypot(dx, dy))
    return reach or hypot(width, height) / 2
