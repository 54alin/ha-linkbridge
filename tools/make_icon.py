from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(r"E:\ha-linkbridge\custom_components\ha_linkbridge\brand")
OUT.mkdir(parents=True, exist_ok=True)
SIZE = 1024


def lerp(a: int, b: int, t: float) -> int:
    return int(a + (b - a) * t)


def gradient(size: int) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pix = image.load()
    left = (11, 99, 206)
    right = (34, 184, 207)
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            pix[x, y] = (
                lerp(left[0], right[0], t),
                lerp(left[1], right[1], t),
                lerp(left[2], right[2], t),
                255,
            )
    return image


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


base = gradient(SIZE)
mask = rounded_mask(SIZE, int(SIZE * 0.22))
image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
image.paste(base, (0, 0), mask)

draw = ImageDraw.Draw(image)
# Two interlocking chain links, drawn as thick rounded rectangles.
w = int(SIZE * 0.30)
h = int(SIZE * 0.17)
gap = int(SIZE * 0.035)
left = (int(SIZE * 0.10), int(SIZE * 0.415), int(SIZE * 0.10) + w, int(SIZE * 0.415) + h)
right = (int(SIZE * 0.90) - w, int(SIZE * 0.415), int(SIZE * 0.90), int(SIZE * 0.415) + h)
width = int(SIZE * 0.052)
draw.rounded_rectangle(left, radius=int(h * 0.5), outline=(255, 255, 255, 255), width=width)
draw.rounded_rectangle(right, radius=int(h * 0.5), outline=(255, 255, 255, 255), width=width)
# Bridge bar connecting the links.
bar_x0 = left[0] + w - gap
bar_x1 = right[0] + gap
bar_y0 = int(SIZE * 0.475)
bar_y1 = int(SIZE * 0.525)
draw.rounded_rectangle(
    (bar_x0, bar_y0, bar_x1, bar_y1),
    radius=int((bar_y1 - bar_y0) / 2),
    fill=(255, 255, 255, 255),
)
# Subtle shine at the top.
shine = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
shine_draw = ImageDraw.Draw(shine)
shine_draw.ellipse(
    (int(-SIZE * 0.2), int(-SIZE * 0.55), int(SIZE * 1.2), int(SIZE * 0.30)),
    fill=(255, 255, 255, 28),
)
image = Image.alpha_composite(image, shine)

image.resize((512, 512), Image.Resampling.LANCZOS).save(OUT / "icon@2x.png")
image.resize((256, 256), Image.Resampling.LANCZOS).save(OUT / "icon.png")
print("wrote", OUT / "icon.png", OUT / "icon@2x.png")
