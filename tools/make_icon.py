"""Draw kslipper's icon (development only; needs Pillow): a till slip on Koenekt dark green with a lime
reprint badge. Writes kslipper.ico (16-256 px) and assets/kslipper.png.

Usage: python tools/make_icon.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

DARK, GREEN, WHITE, GREY, INK = "#17251F", "#73C509", "#FFFFFF", "#B9C6BD", "#17251F"
S = 1024                      # drawn large, then scaled down smoothly


def draw():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((16, 16, S - 16, S - 16), radius=190, fill=DARK)
    # faint hexagon, as in the Koenekt headers
    cx, cy, r = 760, 260, 170
    d.polygon([(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(0, 360, 60)],
              outline="#263A2E", width=14)
    # the slip, with a torn (zigzag) bottom edge
    x0, x1, y0, y1, tooth = 270, 700, 130, 830, 54
    pts = [(x0, y0), (x1, y0), (x1, y1)]
    n = round((x1 - x0) / tooth)
    for i in range(1, n + 1):
        x = x1 - i * (x1 - x0) / n
        pts.append((x + (x1 - x0) / n / 2, y1 + 40))
        pts.append((x, y1))
    d.polygon([(x + 16, y + 20) for x, y in pts], fill="#0E1813")       # shadow
    d.polygon(pts, fill=WHITE)
    d.rectangle((x0 + 60, 200, x1 - 60, 262), fill=GREEN)                # header bar
    for y, w in ((330, 300), (410, 250), (490, 290), (570, 200)):        # printed lines
        d.rounded_rectangle((x0 + 60, y, x0 + 60 + w, y + 34), radius=17, fill=GREY)
    d.rounded_rectangle((x0 + 60, 660, x1 - 60, 712), radius=12, fill=INK)  # bold total
    # lime reprint badge with a circular arrow
    bx, by, br = 745, 760, 190
    d.ellipse((bx - br - 18, by - br - 18, bx + br + 18, by + br + 18), fill=DARK)
    d.ellipse((bx - br, by - br, bx + br, by + br), fill=GREEN)
    ar = 108
    d.arc((bx - ar, by - ar, bx + ar, by + ar), start=-60, end=230, fill=INK, width=44)
    a = math.radians(-60)                      # arrow head at the open end, pointing round into the gap
    px, py = bx + ar * math.cos(a), by + ar * math.sin(a)
    tx, ty = math.sin(a), -math.cos(a)         # direction of travel there
    nx, ny = math.cos(a), math.sin(a)          # outwards
    d.polygon([(px + tx * 78, py + ty * 78), (px + nx * 62 - tx * 6, py + ny * 62 - ty * 6),
               (px - nx * 62 - tx * 6, py - ny * 62 - ty * 6)], fill=INK)
    return im


def main():
    root = Path(__file__).resolve().parents[1]
    im = draw()
    (root / "assets").mkdir(exist_ok=True)
    im.resize((256, 256), Image.Resampling.LANCZOS).save(root / "assets" / "kslipper.png", optimize=True)
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    big = im.resize((256, 256), Image.Resampling.LANCZOS)
    big.save(root / "kslipper.ico", sizes=[(s, s) for s in sizes])
    print("kslipper.ico, assets/kslipper.png")


if __name__ == "__main__":
    main()
