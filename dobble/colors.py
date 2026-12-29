"""Numbered colors stand in for missing photos on the cards."""

import colorsys


def make_palette(count: int) -> list[str]:
    """Return `count` distinct #rrggbb colors, spread over hue and three lightness tiers."""
    palette = []
    for i in range(count):
        lightness = (0.35, 0.55, 0.75)[i % 3]
        rgb = colorsys.hls_to_rgb(i / count, lightness, 0.8)
        palette.append("#" + "".join(f"{round(c * 255):02x}" for c in rgb))
    return palette


def ink_for(color: str) -> str:
    """Black or white, whichever is readable on `color`."""
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return "#000" if 0.299 * r + 0.587 * g + 0.114 * b > 140 else "#fff"
