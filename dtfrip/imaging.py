"""Layout rendering, colour separation, white generation and halftoning."""

import os
from dataclasses import dataclass, field, asdict

import numpy as np
from PIL import Image, ImageCms

Image.MAX_IMAGE_PIXELS = None


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------


@dataclass
class RipSettings:
    # Output
    print_mode: str = "color_white"       # color_white | color | white
    mirror: bool = True                   # DTF prints mirrored onto film
    xdpi: int = 1440
    ydpi: int = 720
    unidirectional: bool = True
    microweave: bool = True
    dot_mode: str = "variable"            # variable | large
    white_channels: list = field(default_factory=lambda: ["LC", "LM"])
    # White layer
    white_density: float = 1.0            # 0..1 of max ink
    white_choke_mm: float = 0.15          # shrink white inside the colour edge
    white_hard_edge: bool = True          # full white wherever alpha passes threshold
    alpha_threshold: float = 0.10         # below this: no ink at all (kills haze)
    knockout: str = "none"                # none | white | transparent
    knockout_threshold: float = 0.12      # luminance below which = "black"
    remove_white_bg: bool = False         # treat near-white pixels as transparent
    white_bg_tolerance: float = 0.06
    # Colour
    color_density: float = 1.0
    ink_limit: float = 2.8                # total CMYK coverage (280 %)
    gcr: float = 0.7                      # black generation amount
    brightness: float = 0.0               # -0.5 .. 0.5
    contrast: float = 0.0                 # -0.5 .. 1
    saturation: float = 1.0               # 0 .. 2
    gamma: float = 1.0
    icc_profile: str = ""                 # optional CMYK output profile (.icc)
    rendering_intent: int = 0             # 0 perceptual 1 rel 2 sat 3 abs

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        s = cls()
        for k, v in d.items():
            if hasattr(s, k):
                setattr(s, k, v)
        return s


# --------------------------------------------------------------------------
# Layout items
# --------------------------------------------------------------------------


class LayoutItem:
    """One placed image on the sheet. Positions/sizes are in inches."""

    _next_id = 1

    def __init__(self, path, image=None):
        self.id = LayoutItem._next_id
        LayoutItem._next_id += 1
        self.path = path
        self.name = os.path.basename(path)
        self.source = image if image is not None else load_image(path)
        dpi = self.source.info.get("dpi", (300, 300))
        try:
            dpi_x = float(dpi[0]) or 300.0
        except Exception:
            dpi_x = 300.0
        if dpi_x < 30:
            dpi_x = 300.0
        self.native_dpi = dpi_x
        self.rotation = 0                 # 0, 90, 180, 270
        self.flip_h = False
        self.x = 0.25
        self.y = 0.25
        w, h = self.source.size
        self.w = w / dpi_x
        self.h = h / dpi_x
        self._cache = None
        self._cache_key = None

    def clone(self):
        c = LayoutItem(self.path, self.source)
        c.native_dpi = self.native_dpi
        c.rotation, c.flip_h = self.rotation, self.flip_h
        c.x, c.y, c.w, c.h = self.x + 0.25, self.y + 0.25, self.w, self.h
        return c

    def transformed(self):
        """Source image with item rotation / flip applied (cached)."""
        key = (self.rotation, self.flip_h)
        if self._cache_key != key:
            im = self.source
            if self.rotation == 90:
                im = im.transpose(Image.Transpose.ROTATE_270)   # clockwise
            elif self.rotation == 180:
                im = im.transpose(Image.Transpose.ROTATE_180)
            elif self.rotation == 270:
                im = im.transpose(Image.Transpose.ROTATE_90)
            if self.flip_h:
                im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            self._cache, self._cache_key = im, key
        return self._cache

    def rotate_cw(self):
        self.rotation = (self.rotation + 90) % 360
        self.w, self.h = self.h, self.w

    def effective_dpi(self):
        im = self.transformed()
        return im.size[0] / self.w if self.w else 0

    def to_dict(self):
        return {"path": self.path, "x": self.x, "y": self.y, "w": self.w, "h": self.h,
                "rotation": self.rotation, "flip_h": self.flip_h}

    @classmethod
    def from_dict(cls, d):
        it = cls(d["path"])
        it.rotation = d.get("rotation", 0)
        it.flip_h = d.get("flip_h", False)
        it.x, it.y, it.w, it.h = d["x"], d["y"], d["w"], d["h"]
        return it


def load_image(path):
    im = Image.open(path)
    info = dict(im.info)
    if im.mode == "CMYK":
        im = im.convert("RGB")
    if im.mode in ("P", "LA", "L", "I", "I;16", "F", "1"):
        im = im.convert("RGBA")
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    im.info.update({k: v for k, v in info.items() if k == "dpi"})
    return im


def auto_arrange(items, sheet_w, gap=0.2, margin=0.25, allow_rotate=True):
    """Shelf packing: tallest first, left to right, top to bottom."""
    usable = sheet_w - 2 * margin
    for it in items:
        if allow_rotate and it.w > usable and it.h <= usable:
            it.rotate_cw()
    order = sorted(items, key=lambda i: i.h, reverse=True)
    x, y, shelf_h = margin, margin, 0.0
    for it in order:
        if x > margin and x + it.w > sheet_w - margin + 1e-6:
            x = margin
            y += shelf_h + gap
            shelf_h = 0.0
        it.x, it.y = x, y
        x += it.w + gap
        shelf_h = max(shelf_h, it.h)
    return (y + shelf_h + margin) if items else 0.0


def content_length(items, margin=0.25):
    if not items:
        return 1.0
    return max(i.y + i.h for i in items) + margin


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def render_rows(items, xdpi, ydpi, sheet_w_in, r0, r1):
    """Composite rows [r0, r1) of the sheet at the given dpi.

    Returns float32 array (H, W, 4) RGBA, background white & transparent.
    """
    W = int(round(sheet_w_in * xdpi))
    H = r1 - r0
    rgb = np.ones((H, W, 3), np.float32)
    a = np.zeros((H, W), np.float32)
    for it in items:
        X0 = int(round(it.x * xdpi))
        Y0 = int(round(it.y * ydpi))
        TW = max(1, int(round(it.w * xdpi)))
        TH = max(1, int(round(it.h * ydpi)))
        ty0, ty1 = max(r0, Y0), min(r1, Y0 + TH)
        if ty0 >= ty1 or X0 >= W or X0 + TW <= 0:
            continue
        src = it.transformed()
        sw, sh = src.size
        box = (0, (ty0 - Y0) * sh / TH, sw, (ty1 - Y0) * sh / TH)
        part = src.resize((TW, ty1 - ty0), Image.Resampling.BICUBIC, box=box)
        p = np.asarray(part, dtype=np.float32) / 255.0
        cx0, cx1 = max(0, X0), min(W, X0 + TW)
        p = p[:, cx0 - X0:cx1 - X0]
        sa = p[..., 3]
        dst_rgb = rgb[ty0 - r0:ty1 - r0, cx0:cx1]
        dst_a = a[ty0 - r0:ty1 - r0, cx0:cx1]
        dst_rgb[:] = p[..., :3] * sa[..., None] + dst_rgb * (1 - sa[..., None])
        dst_a[:] = sa + dst_a * (1 - sa)
    return np.concatenate([rgb, a[..., None]], axis=2)


# --------------------------------------------------------------------------
# Colour separation
# --------------------------------------------------------------------------


_icc_cache = {}


def _icc_transform(path, intent):
    key = (path, intent)
    if key not in _icc_cache:
        srgb = ImageCms.createProfile("sRGB")
        dst = ImageCms.getOpenProfile(path)
        _icc_cache[key] = ImageCms.buildTransform(srgb, dst, "RGB", "CMYK",
                                                  renderingIntent=intent)
    return _icc_cache[key]


def erode(a, rx, ry):
    """Grey-scale erosion (separable min filter) with radii in pixels."""
    if rx <= 0 and ry <= 0:
        return a
    out = a.copy()
    if rx > 0:
        src = out.copy()
        for d in range(1, rx + 1):
            np.minimum(out[:, d:], src[:, :-d], out=out[:, d:])
            np.minimum(out[:, :-d], src[:, d:], out=out[:, :-d])
    if ry > 0:
        src = out.copy()
        for d in range(1, ry + 1):
            np.minimum(out[d:], src[:-d], out=out[d:])
            np.minimum(out[:-d], src[d:], out=out[:-d])
    return out


def separate(rgba, s, xdpi, ydpi):
    """RGBA float strip -> dict of channel coverage (0..1 float32).

    Keys: C, M, Y, K, W
    """
    rgb = rgba[..., :3].copy()
    a = rgba[..., 3].copy()

    if s.remove_white_bg:
        near_white = rgb.min(axis=-1) >= 1.0 - s.white_bg_tolerance
        a[near_white] = 0.0
    a[a < s.alpha_threshold] = 0.0

    # Tonal adjustments
    if s.brightness:
        rgb += s.brightness
    if s.contrast:
        rgb = (rgb - 0.5) * (1.0 + s.contrast) + 0.5
    if s.saturation != 1.0:
        lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2])[..., None]
        rgb = lum + (rgb - lum) * s.saturation
    np.clip(rgb, 0, 1, out=rgb)
    if s.gamma != 1.0:
        rgb = rgb ** (1.0 / s.gamma)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]

    # Black knockout (dark garments)
    ko = None
    if s.knockout != "none" and s.knockout_threshold > 0:
        t = s.knockout_threshold
        ko = np.clip((lum - 0.5 * t) / (0.5 * t), 0.0, 1.0)  # 0 = black

    out = {}
    if s.print_mode in ("color_white", "color"):
        if s.icc_profile and os.path.exists(s.icc_profile):
            im = Image.fromarray((rgb * 255 + 0.5).astype(np.uint8), "RGB")
            cm = ImageCms.applyTransform(im, _icc_transform(s.icc_profile, s.rendering_intent))
            cmyk = np.asarray(cm, dtype=np.float32) / 255.0
            c, m, y, k = (cmyk[..., i] for i in range(4))
        else:
            c, m, y = 1 - rgb[..., 0], 1 - rgb[..., 1], 1 - rgb[..., 2]
            k = np.minimum(np.minimum(c, m), y) * s.gcr
            c, m, y = c - k, m - k, y - k
        c, m, y, k = (ch * s.color_density for ch in (c, m, y, k))
        total = c + m + y + k
        over = total > s.ink_limit
        if over.any():
            cmy = c + m + y
            f = np.where(over & (cmy > 0), np.clip((s.ink_limit - k) / np.maximum(cmy, 1e-6), 0, 1), 1.0)
            c, m, y = c * f, m * f, y * f
        alpha_c = a
        if ko is not None and s.knockout == "transparent":
            alpha_c = a * ko
        for name, ch in (("C", c), ("M", m), ("Y", y), ("K", k)):
            out[name] = np.clip(ch * alpha_c, 0, 1).astype(np.float32)

    if s.print_mode in ("color_white", "white"):
        w = (a > 0).astype(np.float32) if s.white_hard_edge else a.copy()
        if ko is not None:
            w *= ko
        rx = int(round(s.white_choke_mm / 25.4 * xdpi))
        ry = int(round(s.white_choke_mm / 25.4 * ydpi))
        if s.print_mode == "color_white":
            w = erode(w, rx, ry)
        out["W"] = np.clip(w * s.white_density, 0, 1).astype(np.float32)
    return out


# --------------------------------------------------------------------------
# Halftoning
# --------------------------------------------------------------------------


def _blue_noise(n=64, sigma=1.6, seed=7):
    """Void-and-cluster style threshold matrix (values 0..1)."""
    cache = os.path.join(os.path.dirname(__file__), f"_bn{n}.npy")
    if os.path.exists(cache):
        try:
            return np.load(cache)
        except Exception:
            pass
    yy, xx = np.mgrid[0:n, 0:n]
    dy = np.minimum(yy, n - yy)
    dx = np.minimum(xx, n - xx)
    kern = np.exp(-(dx ** 2 + dy ** 2) / (2 * sigma ** 2))
    rng = np.random.default_rng(seed)
    energy = rng.random((n, n)) * 1e-6
    rank = np.zeros((n, n))
    taken = np.zeros((n, n), bool)
    for i in range(n * n):
        e = np.where(taken, np.inf, energy)
        idx = np.unravel_index(np.argmin(e), e.shape)
        taken[idx] = True
        rank[idx] = i
        energy += np.roll(np.roll(kern, idx[0], 0), idx[1], 1)
    m = (rank + 0.5) / (n * n)
    try:
        np.save(cache, m)
    except Exception:
        pass
    return m


_BN = None
_OFFSETS = {"C": (0, 0), "M": (17, 29), "Y": (41, 7), "K": (23, 51), "W": (9, 37)}


_TILE_CACHE = {}


def threshold_tile(name, y0, h, w):
    global _BN
    if _BN is None:
        _BN = _blue_noise().astype(np.float32)
    n = _BN.shape[0]
    key = (name, w)
    tile = _TILE_CACHE.get(key)
    if tile is None:
        oy, ox = _OFFSETS.get(name, (0, 0))
        tile = np.ascontiguousarray(
            np.roll(_BN, (-oy, -ox), axis=(0, 1))[:, np.arange(w) % n])
        if len(_TILE_CACHE) > 20:
            _TILE_CACHE.clear()
        _TILE_CACHE[key] = tile
    return tile[(np.arange(y0, y0 + h)) % n]


def halftone(v, name, y0, dot_mode="variable"):
    """Coverage (0..1) -> uint8 levels 0..3 (none / small / medium / large)."""
    t = threshold_tile(name, y0, v.shape[0], v.shape[1])
    if dot_mode == "large":
        return ((v > t) * 3).astype(np.uint8)
    x = v * np.float32(3.0)
    base = np.floor(x)
    lvl = (base + ((x - base) > t)).astype(np.uint8)
    np.minimum(lvl, 3, out=lvl)
    return lvl


def pack2(levels):
    """uint8 levels (H, W) 0..3 -> 2-bit packed bytes (H, ceil(W/4))."""
    h, w = levels.shape
    pad = (-w) % 4
    if pad:
        levels = np.pad(levels, ((0, 0), (0, pad)))
    l = levels.reshape(h, -1, 4)
    return ((l[..., 0] << 6) | (l[..., 1] << 4) | (l[..., 2] << 2) | l[..., 3]).astype(np.uint8)


# --------------------------------------------------------------------------
# Preview
# --------------------------------------------------------------------------


def preview_layers(items, s, sheet_w_in, sheet_h_in, dpi=60):
    """Return dict of PIL images: composite, color, white, garment, film."""
    H = max(1, int(round(sheet_h_in * dpi)))
    rgba = render_rows(items, dpi, dpi, sheet_w_in, 0, H)
    seps = separate(rgba, s, dpi, dpi)
    W = rgba.shape[1]
    zero = np.zeros((H, W), np.float32)
    c, m, y, k = (seps.get(n, zero) for n in "CMYK")
    w = seps.get("W", zero)
    # Simulated colour layer (subtractive)
    r = (1 - c) * (1 - k)
    g = (1 - m) * (1 - k)
    b = (1 - y) * (1 - k)
    ink_a = np.clip(np.maximum.reduce([c, m, y, k]) * 3, 0, 1)
    color_rgb = np.stack([r, g, b], -1)

    def to_img(arr):
        return Image.fromarray((np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8))

    checker = ((np.indices((H, W)) // 8).sum(0) % 2)[..., None] * 0.08 + 0.88
    color_img = color_rgb * ink_a[..., None] + checker * (1 - ink_a[..., None])
    white_img = np.repeat((0.18 + 0.82 * w)[..., None], 3, -1)
    garment = np.array([0.12, 0.12, 0.14], np.float32)
    on_white = w[..., None] * 1.0 + (1 - w[..., None]) * garment
    gar = on_white * (color_rgb * ink_a[..., None] + (1 - ink_a[..., None]))
    film = color_img[:, ::-1] if s.mirror else color_img
    return {
        "Composite (as printed on film)": to_img(film),
        "Colour channels": to_img(color_img),
        "White channel": to_img(white_img),
        "Simulated on dark garment": to_img(gar),
    }


def estimate_ink_ml(items, s, sheet_w_in, sheet_h_in, drop_pl, dpi=40):
    """Approximate ink use in ml per channel group (colour, white)."""
    H = max(1, int(round(sheet_h_in * dpi)))
    rgba = render_rows(items, dpi, dpi, sheet_w_in, 0, H)
    seps = separate(rgba, s, dpi, dpi)
    scale = (s.xdpi * s.ydpi) / (dpi * dpi)
    vols = np.array((0.0,) + tuple(drop_pl))

    def ml(v):
        if s.dot_mode == "large":
            pl = v * vols[3]
        else:
            pl = np.interp(v * 3, [0, 1, 2, 3], vols)
        return float(pl.sum() * scale * 1e-9)

    res = {}
    res["colour"] = sum(ml(seps[n]) for n in "CMYK" if n in seps)
    res["white"] = ml(seps["W"]) * len(s.white_channels) if "W" in seps else 0.0
    return res
