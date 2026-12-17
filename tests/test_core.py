import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from PIL import Image, ImageDraw
from dtfrip import escp2, imaging, rip

HERE = os.path.dirname(__file__)
SAMPLES = os.path.join(HERE, "..", "samples")

def make_sample(path):
    im = Image.new("RGBA", (900, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((20, 20, 580, 580), fill=(230, 40, 60, 255))
    d.rectangle((420, 150, 880, 450), fill=(20, 20, 20, 255))
    d.text((470, 280), "DTF", fill=(255, 220, 0, 255))
    for i in range(300):
        d.line((600 + i, 480, 600 + i, 590), fill=(0, int(i / 300 * 255), 255, 255))
    im.save(path, dpi=(300, 300))
    return path

def test_packbits():
    rng = np.random.default_rng(1)
    for n in [1, 2, 3, 127, 128, 129, 300, 5000]:
        for kind in range(4):
            if kind == 0: a = rng.integers(0, 256, n, dtype=np.uint8)
            elif kind == 1: a = np.full(n, 7, np.uint8)
            elif kind == 2: a = np.repeat(rng.integers(0, 3, max(1, n // 5), dtype=np.uint8), 5)[:n]
            else: a = rng.integers(0, 2, n, dtype=np.uint8)
            enc = escp2.packbits(a)
            assert escp2.unpackbits_rle(enc, a.size) == a.tobytes(), (n, kind)
    print("packbits OK")

def test_rip():
    p = make_sample(os.path.join(SAMPLES, "sample_logo.png"))
    it = imaging.LayoutItem(p)
    it.x, it.y = 1.0, 0.5
    s = imaging.RipSettings(xdpi=720, ydpi=720)
    out = os.path.join(SAMPLES, "sample_job.prn")
    t = time.time()
    st = rip.rip_to_file([it], s, 13.0, 3.0, out)
    print("rip", round(time.time() - t, 2), "s", st)
    job = escp2.parse_job(open(out, "rb").read())
    print("settings", {k: v for k, v in job["settings"].items() if k != "remote"})
    chans = {}
    for row, name, x, bits, raw in job["lines"]:
        chans.setdefault(name, []).append((row, x, raw))
    print({k: len(v) for k, v in chans.items()})
    # Reconstruct white channel and check it sits inside the artwork, mirrored.
    W = 13 * 720
    img = np.zeros((3 * 720, W), np.uint8)
    for row, x, raw in chans["LC"]:
        b = np.frombuffer(raw, np.uint8)
        lv = np.stack([(b >> 6) & 3, (b >> 4) & 3, (b >> 2) & 3, b & 3], 1).ravel()
        img[row, x:x + lv.size] = lv
    ys, xs = np.nonzero(img)
    print("white bbox rows", ys.min(), ys.max(), "cols", xs.min(), xs.max())
    # artwork: x 1in..4in -> mirrored cols 9..12in = 6480..8640, rows 0.5..2.5in = 360..1800
    assert 6480 <= xs.min() and xs.max() < 8640 and 360 <= ys.min() and ys.max() < 1800
    assert chans["LC"] == chans["LM"]
    Image.fromarray((img * 85).astype(np.uint8)).save(os.path.join(SAMPLES, "decoded_white.png"))
    print("rip OK")

if __name__ == "__main__":
    test_packbits(); test_rip()

def test_separation_rules():
    # opaque red square with a black square inside, on transparent background
    rgba = np.zeros((200, 200, 4), np.float32)
    rgba[..., :3] = 1
    rgba[40:160, 40:160] = (1, 0, 0, 1)
    rgba[80:120, 80:120] = (0, 0, 0, 1)
    s = imaging.RipSettings(white_choke_mm=0.5)
    sep = imaging.separate(rgba, s, 254, 254)        # 0.5 mm = 5 px at 254 dpi
    assert sep["W"][40:45, 100].max() == 0 and sep["W"][46, 100] == 1, "choke"
    assert sep["M"][40, 100] > 0.9, "colour reaches edge"
    assert sep["W"][0:30].max() == 0 and sep["M"][0:30].max() == 0, "transparent = no ink"
    s.knockout = "white"
    sep = imaging.separate(rgba, s, 254, 254)
    assert sep["W"][100, 100] == 0 and sep["K"][100, 100] > 0.5, "knockout white only"
    s.knockout = "transparent"
    sep = imaging.separate(rgba, s, 254, 254)
    assert sep["W"][100, 100] == 0 and sep["K"][100, 100] == 0, "black becomes transparent"
    s2 = imaging.RipSettings(print_mode="color")
    assert "W" not in imaging.separate(rgba, s2, 254, 254)
    s2.remove_white_bg = True
    rgba[..., 3] = 1                                  # JPG-like: white bg, opaque
    sep = imaging.separate(rgba, imaging.RipSettings(remove_white_bg=True), 254, 254)
    assert sep["W"][0:30].max() == 0 and sep["W"][100, 60] == 1, "white bg removal"
    print("separation rules OK")

if __name__ == "__main__":
    test_separation_rules()
