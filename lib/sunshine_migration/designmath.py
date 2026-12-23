# Vendored from design-math (same author, GPL-3.0-or-later): colour conversions in OKLCH and WCAG contrast.
#!/usr/bin/env python3
"""Design math, written once and reused: colour relations, pastel and dark palettes, contrast, and corner radii.

Colours are worked in OKLCH (L lightness 0..1, C chroma, h hue in degrees) because equal steps there look equal to the eye;
HSL is not used for decisions. Standard library only.

    designmath.py palette '#ff9d2f'            relations + pastel + dark palettes + tonal ramp
    designmath.py contrast '#ffffff' '#ff9d2f'  WCAG ratio
    designmath.py fit '#ff9d2f' '#101418' 4.5    nearest colour of the same hue with that contrast on the background
    designmath.py radius 24 8 [border]           inner radius = outer - padding (- border)
"""
from __future__ import annotations

import math
import sys

# ---------- conversions (sRGB <-> OKLab, Bjorn Ottosson's matrices) ----------
def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def _gam(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055

def hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]

def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{round(max(0, min(1, c)) * 255):02x}" for c in rgb)

def rgb_to_oklch(rgb) -> tuple[float, float, float]:
    r, g, b = (_lin(c) for c in rgb)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    b2 = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return L, math.hypot(a, b2), math.degrees(math.atan2(b2, a)) % 360

def _oklch_to_rgb_raw(L: float, C: float, h: float):
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (_gam(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
            _gam(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
            _gam(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s))

def in_gamut(rgb, eps: float = 1e-4) -> bool:
    return all(-eps <= c <= 1 + eps for c in rgb)

def oklch(L: float, C: float, h: float) -> str:
    """Hex of an OKLCH colour; chroma is reduced (never lightness or hue) until it fits sRGB."""
    L = max(0.0, min(1.0, L))
    lo, hi = 0.0, C
    if in_gamut(_oklch_to_rgb_raw(L, C, h)):
        return rgb_to_hex(_oklch_to_rgb_raw(L, C, h))
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if in_gamut(_oklch_to_rgb_raw(L, mid, h)) else (lo, mid)
    return rgb_to_hex(_oklch_to_rgb_raw(L, lo, h))

def parse(c: str) -> tuple[float, float, float]:
    return rgb_to_oklch(hex_to_rgb(c))

# ---------- colour relations (hue rotations at constant L and C) ----------
def rotate(c: str, degrees: float) -> str:
    L, C, h = parse(c)
    return oklch(L, C, (h + degrees) % 360)

def relations(c: str) -> dict[str, list[str]]:
    return {
        "base": [c],
        "complementary": [rotate(c, 180)],                      # opposed
        "analogous": [rotate(c, -30), rotate(c, 30)],           # adjacent
        "split_complementary": [rotate(c, 150), rotate(c, 210)],
        "triadic": [rotate(c, 120), rotate(c, 240)],
        "tetradic": [rotate(c, 90), rotate(c, 180), rotate(c, 270)],
    }

# ---------- tones ----------
def pastel(c: str, L: float = 0.90, chroma_scale: float = 0.32) -> str:
    """Same hue, high lightness, chroma cut to about a third."""
    _, C, h = parse(c)
    return oklch(L, C * chroma_scale, h)

def darkened(c: str, L: float = 0.30, chroma_scale: float = 0.65) -> str:
    """Same hue, low lightness, chroma kept partly so it does not go grey."""
    _, C, h = parse(c)
    return oklch(L, C * chroma_scale, h)

def ramp(c: str, steps=(50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950)) -> dict[int, str]:
    """Tonal ramp: lightness falls linearly from 0.97 (50) to 0.18 (950); chroma follows a bell so the ends are calm."""
    _, C, h = parse(c)
    out = {}
    for s in steps:
        t = s / 1000
        L = 0.97 - (0.97 - 0.18) * ((s - 50) / 900)
        out[s] = oklch(L, C * (0.25 + 0.75 * math.sin(math.pi * min(1, max(0, t * 1.05)))), h)
    return out

def palette(c: str) -> dict:
    rel = relations(c)
    hues = [x for k in ("base", "complementary", "analogous", "triadic") for x in rel[k]]
    return {"relations": rel, "pastel": [pastel(x) for x in hues], "dark": [darkened(x) for x in hues], "ramp": ramp(c)}

# ---------- contrast (WCAG 2) ----------
def luminance(c: str) -> float:
    r, g, b = (_lin(x) for x in hex_to_rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)

def fit_contrast(c: str, background: str, target: float = 4.5) -> str:
    """Move only the lightness of c, away from the background, until the contrast is at least target (hue and chroma kept)."""
    L, C, h = parse(c)
    direction = 1 if luminance(background) < 0.5 else -1
    cur = L
    for _ in range(400):
        col = oklch(cur, C, h)
        if contrast(col, background) >= target:
            return col
        cur += direction * 0.0025
        if not 0 <= cur <= 1:
            break
    return "#ffffff" if direction == 1 else "#000000"

# ---------- geometry ----------
def inner_radius(outer: float, padding: float, border: float = 0.0) -> float:
    """A child inside a rounded parent keeps the same gap along the whole corner when its radius is outer - padding (- border).
    Never negative."""
    return max(0.0, outer - padding - border)

def outer_radius(inner: float, padding: float, border: float = 0.0) -> float:
    return inner + padding + border

def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "palette":
        p = palette(argv[1])
        for k, v in p["relations"].items():
            print(f"{k:20} {' '.join(v)}")
        print(f"{'pastel':20} {' '.join(p['pastel'])}\n{'dark':20} {' '.join(p['dark'])}")
        print(f"{'ramp':20} " + " ".join(f"{k}:{v}" for k, v in p["ramp"].items()))
    elif len(argv) == 3 and argv[0] == "contrast":
        print(f"{contrast(argv[1], argv[2]):.2f}")
    elif len(argv) == 4 and argv[0] == "fit":
        col = fit_contrast(argv[1], argv[2], float(argv[3]))
        print(f"{col}  ({contrast(col, argv[2]):.2f}:1)")
    elif len(argv) in (3, 4) and argv[0] == "radius":
        print(inner_radius(float(argv[1]), float(argv[2]), float(argv[3]) if len(argv) == 4 else 0))
    else:
        print(__doc__)
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
