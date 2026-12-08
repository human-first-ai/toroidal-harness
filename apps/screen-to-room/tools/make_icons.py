# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Draws the app icons (192, 512 and a maskable 512) with Pillow.
# Run once after changing the design: python3 apps/screen-to-room/tools/make_icons.py
import pathlib

from PIL import Image, ImageDraw

OUT = pathlib.Path(__file__).resolve().parents[1] / "web" / "icons"
SLATE, AMBER, CREAM = (30, 36, 43), (217, 160, 91), (244, 239, 230)


def draw(size, safe):
    """Two dots meeting inside a ring: the loom and the threads. `safe` is the usable fraction."""
    s = size * 4  # draw large, then downsample for smooth edges
    im = Image.new("RGB", (s, s), SLATE)
    d = ImageDraw.Draw(im)
    c, r = s / 2, s * safe / 2
    w = max(4, int(r * 0.16))
    d.ellipse([c - r * 0.82, c - r * 0.82, c + r * 0.82, c + r * 0.82], outline=AMBER, width=w)
    for dx in (-0.3, 0.3):
        x = c + dx * r
        d.ellipse([x - r * 0.2, c - r * 0.2, x + r * 0.2, c + r * 0.2], fill=CREAM)
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    draw(192, 0.9).save(OUT / "icon-192.png", optimize=True)
    draw(512, 0.9).save(OUT / "icon-512.png", optimize=True)
    draw(512, 0.72).save(OUT / "icon-maskable-512.png", optimize=True)  # inside the 80% safe zone
    print("icons written to", OUT)
