"""Draws the app icon (ink drop over a CMYK + white bar) -> packaging/app.ico"""
import os
from PIL import Image, ImageDraw

def draw(n):
    s = 4  # supersample
    N = n * s
    im = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, N - 1, N - 1), radius=N // 5, fill=(31, 35, 41, 255))
    # ink drop
    cx, top, r = N / 2, N * 0.12, N * 0.24
    cy = N * 0.50
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(47, 140, 255, 255))
    d.polygon([(cx, top), (cx - r * 0.93, cy - r * 0.35), (cx + r * 0.93, cy - r * 0.35)], fill=(47, 140, 255, 255))
    d.ellipse((cx - r * 0.55, cy - r * 0.25, cx - r * 0.2, cy + r * 0.1), fill=(160, 205, 255, 255))
    # channel bar: C M Y K W
    cols = [(0, 174, 239), (236, 0, 140), (255, 221, 0), (20, 20, 20), (245, 245, 245)]
    x0, x1, y0, y1 = N * 0.14, N * 0.86, N * 0.80, N * 0.90
    w = (x1 - x0) / len(cols)
    for i, c in enumerate(cols):
        d.rectangle((x0 + i * w, y0, x0 + (i + 1) * w, y1), fill=c + (255,), outline=(70, 70, 70, 255))
    return im.resize((n, n), Image.Resampling.LANCZOS)

here = os.path.dirname(os.path.abspath(__file__))
big = draw(256)
big.save(os.path.join(here, "app.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
big.save(os.path.join(here, "app_icon.png"))
print("icon written")

# Installer welcome/finish side banner (164 x 314, 24-bit BMP)
ban = Image.new("RGB", (164, 314), (31, 35, 41))
d = ImageDraw.Draw(ban)
for i in range(314):
    d.line((0, i, 163, i), fill=(31 + i // 30, 35 + i // 28, 41 + i // 20))
logo = draw(112)
ban.paste(logo, (26, 54), logo)
cols = [(0, 174, 239), (236, 0, 140), (255, 221, 0), (20, 20, 20), (245, 245, 245)]
for k, c in enumerate(cols):
    d.rectangle((0, 300 + 0, 163, 313), fill=None)
    d.rectangle((k * 33, 302, k * 33 + 32, 313), fill=c)
d.text((82, 196), "DTF Studio", fill=(230, 233, 239), anchor="mm", font_size=18)
d.text((82, 220), "RIP", fill=(47, 140, 255), anchor="mm", font_size=18)
ban.save(os.path.join(here, "welcome.bmp"))
print("banner written")
