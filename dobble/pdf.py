"""Print-ready PDF: every color is CMYK, and there is no transparency or font to go wrong.

Symbols are placed exactly as on the Cards page. Each picture is stored once, however many
cards show it. Colors are converted for FOGRA39, the usual European standard for coated
paper; the profile is included in the PDF so that print shops know.
"""

import io
import zlib
from functools import cache
from math import cos, radians, sin
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps

from .colors import ink_for, make_palette
from .deck import generate_deck, symbols_needed
from .layout import layout_card
from .sheet import Sheet
from .store import State

PROFILE = Path(__file__).parent / "profiles" / "FOGRA39L_coated.icc"
DPI = 300
MM = 72 / 25.4  # PDF points
KAPPA = 0.5523  # makes four Bézier curves look like a circle


def render_pdf(state: State, files: dict[str, bytes], sheet: Sheet) -> bytes:
    """`files` holds the WebP file of each image id."""
    total = symbols_needed(state.per_card)
    deck = generate_deck(range(total), state.per_card, state.seed)
    cards = [
        list(zip(card, layout_card(len(card), state.seed, i), strict=True))
        for i, card in enumerate(deck.cards)
    ]
    largest: dict[int, float] = {}  # radius of each symbol where it is printed largest
    for card in cards:
        for number, spot in card:
            largest[number] = max(largest.get(number, 0), spot.radius)

    pdf = _Pdf()
    card_radius = sheet.diameter / 2 * MM
    colors = make_palette(total)
    pictures = {}  # symbol number -> its size, for a symbol of radius 1
    for number, radius in largest.items():
        pixels = radius * card_radius / 72 * DPI  # needed for that radius
        image = state.image(number)
        if image:
            picture, profile = _open(files[image.id])
            scale = min(1, pixels / image.reach)
            size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
            picture = picture.resize(size, Image.Resampling.LANCZOS)
            pictures[number] = image.width / image.reach, image.height / image.reach
        else:
            picture, profile = _placeholder(number, colors[number], round(pixels * 2)), None
            pictures[number] = 2, 2
        pdf.add_image(f"S{number}", _to_cmyk(picture, profile))

    back_radius = card_radius + sheet.bleed * MM
    if state.back:
        picture, profile = _open(files[state.back.id])
        side = min(*picture.size, round(back_radius * 2 / 72 * DPI))
        picture = ImageOps.fit(picture, (side, side), Image.Resampling.LANCZOS)
        pdf.add_image("Back", _to_cmyk(picture, profile))

    width, height = sheet.width * MM, sheet.height * MM
    for start in range(0, len(cards), len(sheet.spots)):
        batch = cards[start : start + len(sheet.spots)]
        # PDF measures from the bottom left corner, with y going up.
        centers = [(x * MM, height - y * MM) for x, y in sheet.spots[: len(batch)]]
        front = ["0 0 0 0.4 K 0.25 w"]  # thin gray cutting lines
        for card, (cx, cy) in zip(batch, centers, strict=True):
            for number, spot in card:
                radius = spot.radius * card_radius
                w, h = pictures[number]
                rotation = spot.rotation if state.image(number) else 0
                x, y = cx + spot.x * card_radius, cy - spot.y * card_radius
                front.append(_draw(f"S{number}", x, y, radius, w * radius, h * radius, rotation))
            front.append(_circle(cx, cy, card_radius) + " S")
        pdf.add_page(width, height, front)
        if state.back:
            # Mirrored, so each back lands behind its card once the sheet is flipped.
            side = back_radius * 2
            pdf.add_page(
                width,
                height,
                [_draw("Back", width - x, y, back_radius, side, side, 0) for x, y in centers],
            )
    return pdf.finish()


def _open(webp: bytes) -> tuple[Image.Image, bytes | None]:
    """The picture on white, like the card, and its color profile."""
    image = Image.open(io.BytesIO(webp))
    profile = image.info.get("icc_profile")
    image = image.convert("RGBA")
    white = Image.new("RGBA", image.size, "white")
    return Image.alpha_composite(white, image).convert("RGB"), profile


def _placeholder(number: int, color: str, side: int) -> Image.Image:
    image = Image.new("RGB", (side, side), color)
    font = ImageFont.load_default(side * 0.4)
    middle = side / 2, side / 2
    ImageDraw.Draw(image).text(middle, str(number), ink_for(color), font, anchor="mm")
    return image


def _to_cmyk(image: Image.Image, profile: bytes | None) -> Image.Image:
    if profile:
        try:
            return ImageCms.applyTransform(image, _transform(profile))
        except (ImageCms.PyCMSError, OSError):
            pass  # a broken or unusual profile: treat the picture as sRGB, as browsers do
    return ImageCms.applyTransform(image, _srgb_transform())


@cache
def _srgb_transform():
    return _transform(None)


def _transform(profile: bytes | None):
    source = io.BytesIO(profile) if profile else ImageCms.createProfile("sRGB")
    return ImageCms.buildTransform(
        source,
        str(PROFILE),
        "RGB",
        "CMYK",
        ImageCms.Intent.RELATIVE_COLORIMETRIC,
        ImageCms.Flags.BLACKPOINTCOMPENSATION,
    )


def _draw(name: str, x: float, y: float, radius: float, w: float, h: float, rotation: float) -> str:
    """An image centered on (x, y), turned clockwise and cut to a circle."""
    angle = radians(-rotation)
    a, b, c, d = w * cos(angle), w * sin(angle), -h * sin(angle), h * cos(angle)
    matrix = _numbers(a, b, c, d, x - (a + c) / 2, y - (b + d) / 2)
    return f"q {_circle(x, y, radius)} W n {matrix} cm /{name} Do Q"


def _circle(x: float, y: float, r: float) -> str:
    k = r * KAPPA
    curves = (
        (x + r, y + k, x + k, y + r, x, y + r),
        (x - k, y + r, x - r, y + k, x - r, y),
        (x - r, y - k, x - k, y - r, x, y - r),
        (x + k, y - r, x + r, y - k, x + r, y),
    )
    return f"{_numbers(x + r, y)} m " + " ".join(f"{_numbers(*c)} c" for c in curves) + " h"


def _numbers(*values: float) -> str:
    return " ".join(f"{value:.3f}" for value in values)


class _Pdf:
    """The few parts of the PDF format needed here."""

    def __init__(self):
        self.objects: list[bytes] = [b"", b""]  # the catalog and page list, filled in last
        self.images: list[str] = []
        self.pages: list[int] = []

    def _add(self, body: str, stream: bytes | None = None) -> int:
        data = body.encode()
        if stream is not None:
            data = f"<< {body} /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        self.objects.append(data)
        return len(self.objects)

    def add_image(self, name: str, image: Image.Image) -> None:
        out = io.BytesIO()
        image.save(out, "JPEG", quality=92, subsampling=0)
        # Pillow, like Photoshop, writes CMYK JPEGs inverted; Decode turns them back.
        number = self._add(
            f"/Type /XObject /Subtype /Image /Width {image.width} /Height {image.height} "
            "/ColorSpace /DeviceCMYK /BitsPerComponent 8 /Filter /DCTDecode "
            "/Decode [1 0 1 0 1 0 1 0]",
            out.getvalue(),
        )
        self.images.append(f"/{name} {number} 0 R")

    def add_page(self, width: float, height: float, content: list[str]) -> None:
        """Add the images first."""
        stream = self._add("/Filter /FlateDecode", zlib.compress("\n".join(content).encode()))
        box = f"[0 0 {_numbers(width, height)}]"
        self.pages.append(
            self._add(
                f"<< /Type /Page /Parent 2 0 R /MediaBox {box} /TrimBox {box} "
                f"/Contents {stream} 0 R /Resources << /XObject << {' '.join(self.images)} >> >> >>"
            )
        )

    def finish(self) -> bytes:
        profile = self._add("/N 4 /Filter /FlateDecode", zlib.compress(PROFILE.read_bytes()))
        self.objects[0] = (
            "<< /Type /Catalog /Pages 2 0 R /OutputIntents [ << /Type /OutputIntent /S /GTS_PDFX "
            "/OutputConditionIdentifier (FOGRA39) /RegistryName (http://www.color.org) "
            f"/Info (Coated FOGRA39) /DestOutputProfile {profile} 0 R >> ] "
            # Printing at "fit to page" would change the size of the cards.
            "/ViewerPreferences << /PrintScaling /None /Duplex /DuplexFlipLongEdge >> >>"
        ).encode()
        kids = " ".join(f"{page} 0 R" for page in self.pages)
        self.objects[1] = f"<< /Type /Pages /Count {len(self.pages)} /Kids [{kids}] >>".encode()

        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(self.objects, 1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        size = len(offsets) + 1
        out += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
        out += b"".join(f"{offset:010} 00000 n \n".encode() for offset in offsets)
        out += f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(out)
