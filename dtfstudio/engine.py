"""Print engine: color separation, halftoning and software-weaved ESC/P2 output.

Job setup, nozzle pitch and droplet code follow what Epson's own Windows driver
sends to a Stylus Photo 1390 (captured to a file and decoded).

The head has 90 nozzles per channel at 90 per inch, so neighbouring
nozzles are several raster rows apart.  The engine interleaves passes itself:

    row printed by nozzle j in pass p  =  p * advance + j * step

With `advance` coprime to `step`, a band of (advance * n) nozzles visits every
row exactly n times.  Color and white get separate nozzle bands, which is what
puts one layer down before the other on film.
"""

import copy
import os
import struct
from dataclasses import asdict, dataclass, field, fields
from math import gcd

import numpy as np
from PIL import Image, ImageCms

from dtfrip.escp2 import COLOR_CODES, EXIT_PACKET_MODE, packbits, paren, remote
from dtfrip.imaging import halftone, pack2, render_rows

UNIT = 1440          # positioning units per inch
NOZZLE_DPI = 90     # vertical nozzle pitch
HEAD = 89            # nozzle gaps from the first to the last nozzle
RESOLUTIONS = ("720x360", "720x720", "1440x720", "1440x1440")
# Finishes any raster block a cancelled or restarted job left open. The printer
# ignores NULs otherwise.
FLUSH = bytes(450_000)
CHANNELS = ("K", "C", "M", "Y", "LC", "LM")

MODELS = {
    "Stylus Photo 1390 / 1400": {"width": 13.0, "nozzles": 90, "drops": (1.5, 4.0, 8.0)},
}

MEDIA = {
    "Roll film 13 in": (13.0, None),
    "Roll film 12 in": (12.0, None),
    "A3+ sheet  13 x 19 in": (13.0, 19.0),
    "A3 sheet  11.7 x 16.5 in": (11.69, 16.54),
    "A4 sheet  8.3 x 11.7 in": (8.27, 11.69),
    "Letter  8.5 x 11 in": (8.5, 11.0),
    "Custom": (13.0, 19.0),
}


@dataclass
class Settings:
    # Printer
    model: str = "Stylus Photo 1390 / 1400"
    media: str = "A3+ sheet  13 x 19 in"
    custom_w: float = 13.0
    custom_h: float = 19.0
    resolution: str = "720x720"
    mirror: bool = True
    x_offset_mm: float = 0.0
    y_offset_mm: float = 0.0
    # Head movement
    unidirectional: bool = True
    color_passes: int = 2
    white_passes: int = 2
    white_layers: int = 1
    layer_order: str = "color_first"     # color_first | white_first | together
    nozzle_first: int = 1
    nozzle_last: int = 90
    head_dpi: int = 720
    feed_comp: float = 0.0               # percent
    # Droplets
    dot_mode: str = "variable"           # variable | small | medium | large
    droplet_code: int = 0x21             # what the Epson driver uses
    # Channel routing
    print_mode: str = "color_white"      # color_white | color | white
    white_slots: str = "LC+LM"
    # White
    white_density: float = 100.0
    white_choke_mm: float = 0.15
    white_source: str = "solid"          # solid | alpha | luminance
    alpha_threshold: float = 10.0
    knockout: str = "none"               # none | white | transparent
    knockout_threshold: float = 12.0
    remove_white_bg: bool = False
    white_bg_tolerance: float = 6.0
    # Color
    brightness: float = 0.0
    contrast: float = 0.0
    saturation: float = 0.0
    gamma: float = 1.0
    hue: float = 0.0
    color_density: float = 100.0
    ink_limit: float = 280.0
    gcr: float = 85.0
    black_start: float = 0.0
    limit_C: float = 100.0
    limit_M: float = 100.0
    limit_Y: float = 100.0
    limit_K: float = 100.0
    tone_C: float = 1.0
    tone_M: float = 1.0
    tone_Y: float = 1.0
    tone_K: float = 1.0
    icc_profile: str = ""
    intent: int = 1
    black_point: bool = True

    @property
    def dpi(self):
        x, y = self.resolution.split("x")
        return int(x), int(y)

    @property
    def slots(self):
        return self.white_slots.split("+")

    def media_size(self):
        if self.media == "Custom":
            return self.custom_w, self.custom_h
        return MEDIA.get(self.media, (13.0, 19.0))

    def to_dict(self):
        return asdict(self)

    def update(self, d):
        """Apply a dict, ignoring unknown keys and values of the wrong type."""
        for f in fields(self):
            if f.name not in d:
                continue
            old, v = getattr(self, f.name), d[f.name]
            if isinstance(old, bool) or isinstance(old, str):
                ok = type(v) is type(old)
            else:
                ok = isinstance(v, (int, float)) and not isinstance(v, bool)
                v = type(old)(v) if ok else v
            if ok:
                setattr(self, f.name, v)
        if self.resolution not in RESOLUTIONS:
            self.resolution = "720x720"
        if self.model not in MODELS:
            self.model = next(iter(MODELS))
        if self.media not in MEDIA:
            self.media = "A3+ sheet  13 x 19 in"


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------ color

_icc = {}


def _transform(path, intent, bpc):
    key = (path, intent, bpc)
    if key not in _icc:
        flags = ImageCms.Flags.BLACKPOINTCOMPENSATION if bpc else ImageCms.Flags.NONE
        _icc[key] = ImageCms.buildTransform(
            ImageCms.createProfile("sRGB"), ImageCms.getOpenProfile(path), "RGB", "CMYK",
            renderingIntent=ImageCms.Intent(intent), flags=flags)
    return _icc[key]


def check_icc(path):
    """Raise if the file is not a usable CMYK output profile."""
    prof = ImageCms.getOpenProfile(path)
    if prof.profile.xcolor_space.strip() != "CMYK":
        raise ValueError("This is not a CMYK printer profile.")
    _transform(path, 1, True)


def _min_window(a, r, axis):
    """Running minimum over [-r, r], in log2(r) steps."""
    if r <= 0:
        return a
    a = np.moveaxis(a, axis, 0)
    n, size = a.shape[0], 2 * r + 1
    out = np.pad(a, ((r, r), (0, 0)), mode="edge")
    have = 1
    while have < size:
        d = min(have, size - have)
        out = np.minimum(out[:-d], out[d:])
        have += d
    return np.moveaxis(out[:n], 0, axis)


def _luma(rgb):
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


def separate(rgba, s, xdpi, ydpi):
    """Float RGBA -> {C, M, Y, K, W: coverage 0..1}."""
    rgb, a = rgba[..., :3].copy(), rgba[..., 3].copy()
    if s.remove_white_bg:
        a[rgb.min(-1) >= 1 - s.white_bg_tolerance / 100] = 0
    a[a < max(s.alpha_threshold / 100, 1e-4)] = 0

    if s.hue:
        t = np.deg2rad(s.hue)
        c, n = np.cos(t), np.sin(t)
        lr, lg, lb = 0.299, 0.587, 0.114
        m = np.array([
            [lr + c * (1 - lr) - n * lr, lg - c * lg - n * lg, lb - c * lb + n * (1 - lb)],
            [lr - c * lr + n * 0.143, lg + c * (1 - lg) + n * 0.140, lb - c * lb - n * 0.283],
            [lr - c * lr - n * (1 - lr), lg - c * lg + n * lg, lb + c * (1 - lb) + n * lb],
        ], np.float32)
        rgb = rgb @ m.T
    if s.brightness:
        rgb = rgb + s.brightness / 200
    if s.contrast:
        rgb = (rgb - 0.5) * (1 + s.contrast / 100) + 0.5
    if s.saturation:
        l = _luma(rgb)[..., None]
        rgb = l + (rgb - l) * (1 + s.saturation / 100)
    rgb = np.clip(rgb, 0, 1)
    if s.gamma != 1:
        rgb = rgb ** (1 / s.gamma)
    lum = _luma(rgb)

    ko = None
    if s.knockout != "none" and s.knockout_threshold > 0:
        t = s.knockout_threshold / 100
        ko = np.clip((lum - 0.5 * t) / (0.5 * t), 0, 1)

    # Finer grids hold more dots per inch, so each gets proportionally less ink.
    x, y = s.dpi
    ink = min(1.0, 720 * 720 / (x * y))
    out = {}
    if s.print_mode != "white":
        if s.icc_profile:
            im = Image.fromarray((rgb * 255 + 0.5).astype(np.uint8))
            im = ImageCms.applyTransform(im, _transform(s.icc_profile, s.intent, s.black_point))
            ch = [x for x in np.moveaxis(np.asarray(im, np.float32) / 255, -1, 0)]
        else:
            cmy = 1 - rgb
            grey = cmy.min(-1)
            st = min(s.black_start / 100, 0.99)
            k = np.clip((grey - st) / (1 - st), 0, 1) * s.gcr / 100
            # Remove only what black already covers, so dark colors stay dark.
            ch = [(cmy[..., i] - k) / np.maximum(1 - k, 1e-3) for i in range(3)] + [k]
        c, m, y, k = (
            np.clip(v, 0, 1) ** (1 / getattr(s, "tone_" + n))
            * getattr(s, "limit_" + n) / 100 * s.color_density / 100
            for n, v in zip("CMYK", ch))
        cmy = c + m + y
        room = np.clip((s.ink_limit / 100 - k) / np.maximum(cmy, 1e-6), 0, 1)
        cover = a * ko if ko is not None and s.knockout == "transparent" else a
        for n, v in (("C", c * room), ("M", m * room), ("Y", y * room), ("K", k)):
            out[n] = np.clip(v * cover * ink, 0, 1).astype(np.float32)

    if s.print_mode != "color":
        if s.white_source == "solid":
            w = (a > 0).astype(np.float32)
        elif s.white_source == "alpha":
            w = a.copy()
        else:
            # Less white under dark colors, where it is barely visible.
            w = (a > 0) * (0.45 + 0.55 * lum)
        if ko is not None:
            w = w * ko
        if s.print_mode == "color_white":
            w = _min_window(w, int(round(s.white_choke_mm / 25.4 * xdpi)), 1)
            w = _min_window(w, int(round(s.white_choke_mm / 25.4 * ydpi)), 0)
        out["W"] = np.clip(w * s.white_density / 100 * min(1.0, 2 * ink), 0, 1).astype(np.float32)
    return out


def levels(cov, name, y0, dot_mode):
    if dot_mode == "variable":
        return halftone(cov, name, y0, "variable")
    size = {"small": 1, "medium": 2, "large": 3}[dot_mode]
    return (halftone(cov, name, y0, "large") > 0).astype(np.uint8) * np.uint8(size)


# ------------------------------------------------------------------ preview


def preview(items, s, w_in, h_in, dpi=70):
    """RGB uint8 arrays for each canvas view, plus estimated ink in ml."""
    H = max(1, int(round(h_in * dpi)))
    rgba = render_rows(items, dpi, dpi, w_in, 0, H)
    sep = separate(rgba, s, dpi, dpi)
    zero = np.zeros(rgba.shape[:2], np.float32)
    c, m, y, k = (sep.get(n, zero) for n in "CMYK")
    w = sep.get("W", zero)
    x, yd = s.dpi
    f = min(1.0, 720 * 720 / (x * yd))
    c, m, y, k = (v / f for v in (c, m, y, k))
    ink = np.stack([(1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)], -1)
    garment = np.array([0.085, 0.087, 0.095], np.float32)
    on = np.minimum(w / min(1.0, 2 * f) * 1.15, 1)[..., None]
    film = np.array([0.80, 0.82, 0.83], np.float32)
    views = {
        "color": ink,
        "white": film * 0.28 * (1 - on) + on,
        "garment": (on + (1 - on) * garment) * ink,
    }
    views = {n: (np.clip(v, 0, 1) * 255 + 0.5).astype(np.uint8) for n, v in views.items()}
    vol = np.array((0.0,) + MODELS[s.model]["drops"])
    one = {"small": 1, "medium": 2, "large": 3}.get(s.dot_mode)

    def ml(v):
        pl = v * vol[one] if one else np.interp(v * 3, range(4), vol)
        return float(pl.sum()) * x * yd / dpi ** 2 * 1e-9
    per = {n: ml(sep[n]) for n in "CMYK" if n in sep}
    white = ml(w) * s.white_layers
    if "W" in sep:
        for slot in s.slots:
            per[slot] = per.get(slot, 0.0) + white
    return views, {"color": sum(per[n] for n in "CMYK" if n in per),
                   "white": white * len(s.slots) if "W" in sep else 0.0, "channels": per}


# ------------------------------------------------------------------ weave


@dataclass
class Band:
    channels: list        # [(source name, [printer channels])]
    passes: int           # visits that together complete one row
    layers: int = 1       # how many complete layers to lay down
    offset: int = 0       # first nozzle

    @property
    def visits(self):
        return self.passes * self.layers


@dataclass
class Plan:
    step: int
    advance: int
    hx: int
    bands: list = field(default_factory=list)
    nozzles: int = 0


def make_plan(s, channels=None):
    """Work out nozzle bands and paper advance for the current settings."""
    xdpi, ydpi = s.dpi
    step = ydpi // NOZZLE_DPI
    hx = max(1, xdpi // s.head_dpi)

    def whole(n):
        return max(hx, -(-int(n) // hx) * hx)
    if channels is not None:
        bands, stacked = [Band([(c, [c]) for c in channels], whole(s.color_passes))], False
    else:
        bands = []
        if s.print_mode != "color":
            bands.append(Band([("W", s.slots)], whole(s.white_passes), max(1, s.white_layers)))
        if s.print_mode != "white":
            bands.append(Band([(c, [c]) for c in "KCMY"], whole(s.color_passes)))
        stacked = len(bands) == 2 and s.layer_order != "together"
        # Rows are met by the highest nozzles first, so the last band prints first.
        if stacked and s.layer_order == "white_first":
            bands.reverse()
    total = MODELS[s.model]["nozzles"]
    first = min(max(1, s.nozzle_first), total) - 1
    last = min(max(first + 1, s.nozzle_last), total)
    visits = [b.visits for b in bands]
    need = sum(visits) if stacked else max(visits)
    adv = (last - first) // need
    if adv < 1:
        raise ValueError("Too few nozzles for this many passes. Lower the passes or white "
                         "layers, or enable more nozzles.")
    while gcd(adv, step) != 1:
        adv -= 1
    at = first
    for b in bands:
        b.offset = at
        if stacked:
            at += b.visits * adv
    return Plan(step, adv, hx, bands, max(b.offset + b.visits * adv for b in bands))


# Print-time model for the Stylus Photo 1390 / 1400.  Each head sweep costs a fixed
# overhead (paper advance, acceleration) plus the printed width at sweep speed;
# one-way printing adds a fast return.  The app scales the result by a factor it
# learns from how long real prints take.
SWEEP_IPS, RETURN_IPS, SWEEP_OVERHEAD_S, PAGE_S = 20.0, 40.0, 0.35, 12.0


def estimate_seconds(s, height_in, width_in, factor=1.0):
    """Rough time to print rows `height_in` tall and `width_in` wide, in seconds."""
    passes = plan_summary(s, max(height_in, 0.05))["passes"]
    travel = min(max(width_in, 0.5) + 1.0, MODELS[s.model]["width"] + 1.5)
    sweep = SWEEP_OVERHEAD_S + travel / SWEEP_IPS
    if s.unidirectional:
        sweep += travel / RETURN_IPS
    return (PAGE_S + passes * sweep) * factor


def plan_summary(s, height_in):
    p = make_plan(s)
    ydpi = s.dpi[1]
    return {"passes": int((height_in * ydpi + (p.nozzles - 1) * p.step) / p.advance) + 1,
            "advance": p.advance / ydpi}


class _Writer:
    def __init__(self, fh):
        self.fh, self.n = fh, 0

    def __call__(self, b):
        self.fh.write(b)
        self.n += len(b)


def _v_unit(s):
    """Film feed unit: one row, or the finest step when correcting the feed."""
    return 1 if s.feed_comp else UNIT // s.dpi[1]


def wake():
    """Return the printer to a known state, whatever it received before."""
    return FLUSH + EXIT_PACKET_MODE + b"\x1b@\x1b@"


def _start_page(w, s, width_in, length_in):
    """Same sequence and units as the Epson driver (page unit 1/360 in)."""
    xdpi, _ = s.dpi
    length, width = int(round(length_in * 360)), int(round(width_in * 360))
    w(wake() + remote(("JS", b"\0\0\0\0")) + b"\x1b@\x1b@")
    w(remote(("PM", b"\0\0"), ("DP", b"\0\0"), ("IR", b"\0\3"), ("SN", b"\0"),
             ("MI", b"\0\1\0\1"), ("US", b"\0\0\1"), ("US", b"\0\1\0"),
             ("US", b"\0\2\0"), ("FP", b"\0\0\0"), ("PP", b"\0\1\xff")))
    w(paren("G", b"\x01"))
    w(paren("U", struct.pack("<BBBH", UNIT // 360, _v_unit(s), UNIT // xdpi, UNIT)))
    w(b"\x1bU" + bytes([s.unidirectional]))
    w(paren("i", b"\x00"))
    w(b"\x1b\x191")
    w(paren("C", struct.pack("<I", length)))
    # The page starts one head height early, so every nozzle can reach row 0.
    w(paren("c", struct.pack("<ii", -HEAD * 360 // NOZZLE_DPI, length - 40)))
    w(paren("S", struct.pack("<II", width, length)))
    w(paren("K", b"\x00\x02"))
    w(paren("D", struct.pack("<HBB", 14400, 14400 // NOZZLE_DPI,
                             14400 // min(s.head_dpi, xdpi))))
    w(paren("m", b"\x41"))
    w(paren("e", bytes([0, s.droplet_code])))


def _end_page(w):
    w(b"\x0c\x1b@" + remote(("IR", b"\0\2"), ("LD", b"")))
    w(b"\x1b@" + remote(("LD", b""), ("JE", b"\0")))


def weave(fh, s, source, x0, width, r_first, r_end, sheet_w, sheet_h, plan,
          progress=None, cancel=None, strip=128):
    """Write a software-weaved job.

    source(r0, r1) -> {name: uint8 levels (r1-r0, width)}; x0 is the column of
    its first pixel.  Rows outside [r_first, r_end) are blank.
    """
    xdpi, ydpi = s.dpi
    S, A, hx = plan.step, plan.advance, plan.hx
    names = [n for b in plan.bands for n, _ in b.channels]
    span = (plan.nozzles - 1) * S
    cap = span + 2 * strip + A
    ring = {n: np.zeros((cap, width), np.uint8) for n in names}
    dots = {n: np.zeros(4, np.int64) for n in names}
    made = r_first

    p = (r_first - span) // A
    p_end = (r_end - 1) // A
    comp = 1 + s.feed_comp / 100
    v_unit = UNIT / ydpi / _v_unit(s)
    w = _Writer(fh)
    _start_page(w, s, sheet_w, sheet_h * comp)
    pos, total, p0 = 0, max(1, p_end - p), p
    while p <= p_end:
        if cancel and cancel():
            raise Cancelled()
        base = p * A
        while made < min(r_end, base + span + 1):
            r1 = min(r_end, made + strip)
            idx = np.arange(made, r1) % cap
            got = source(made, r1)
            for n in names:
                lv = got.get(n)
                ring[n][idx] = 0 if lv is None else lv
                if lv is not None:
                    dots[n] += np.bincount(lv.ravel(), minlength=4)[:4]
            made = r1
        blocks = []
        for b in plan.bands:
            turn = (p // S) % b.passes
            phase, sub, share = turn % hx, turn // hx, b.passes // hx
            count = b.visits * A
            rows = base + (b.offset + np.arange(count)) * S
            live = (rows >= r_first) & (rows < r_end)
            if not live.any():
                continue
            for n, outs in b.channels:
                lv = np.zeros((count, len(range(phase, width, hx))), np.uint8)
                lv[live] = ring[n][rows[live] % cap][:, phase::hx]
                if share > 1:
                    cols = np.arange(lv.shape[1])[None, :]
                    lv[(cols + rows[:, None]) % share != sub] = 0
                packed = pack2(lv)
                used = np.flatnonzero(packed.any(0))
                if used.size == 0:
                    continue
                lo, hi = int(used[0]), int(used[-1]) + 1
                nb = hi - lo
                blank = packbits(np.zeros(nb, np.uint8)) * b.offset
                data = blank + b"".join(packbits(row) for row in packed[:, lo:hi])
                x = int(round((x0 + phase + lo * 4 * hx) ))
                for o in outs:
                    blocks.append(paren("$", struct.pack("<I", x)) + b"\x1bi"
                                  + bytes([COLOR_CODES[o], 1, 2])
                                  + struct.pack("<HH", nb, b.offset + count) + data + b"\r")
        if blocks:
            target = int(round((base + HEAD * S) * v_unit * comp))
            if target > pos:
                w(paren("v", struct.pack("<I", target - pos)))
                pos = target
            for blk in blocks:
                w(blk)
        if progress:
            progress((p - p0) / total, f"Pass {p - p0 + 1} of {p_end - p0 + 1}")
        p += 1
    _end_page(w)
    return {"bytes": w.n, "dots": dots, "passes": p_end - p0 + 1}


# ------------------------------------------------------------------ jobs


def _ink(dots, plan, s):
    vol = np.array((0.0,) + MODELS[s.model]["drops"])
    ml = {"color": 0.0, "white": 0.0, "channels": {}}
    for b in plan.bands:
        for n, outs in b.channels:
            kind = "white" if n == "W" else "color"
            one = float((dots[n] * vol).sum()) * 1e-9 * b.layers
            ml[kind] += one * len(outs)
            for o in outs:
                ml["channels"][o] = ml["channels"].get(o, 0.0) + one
    return ml


def rip(items, s, sheet_w, sheet_h, path, progress=None, cancel=None):
    """RIP placed artwork to an ESC/P2 file. Returns job statistics."""
    s = copy.copy(s)
    xdpi, ydpi = s.dpi
    W, H = int(round(sheet_w * xdpi)), int(round(sheet_h * ydpi))
    dx, dy = s.x_offset_mm / 25.4, s.y_offset_mm / 25.4
    placed = []
    for it in items:
        c = copy.copy(it)
        c.x, c.y = it.x + (-dx if s.mirror else dx), it.y + dy
        placed.append(c)
    left = max(0, int(min(i.x for i in placed) * xdpi) - 2)
    right = min(W, int(max(i.x + i.w for i in placed) * xdpi) + 2)
    top = max(0, int(min(i.y for i in placed) * ydpi) - 1)
    bottom = min(H, int(max(i.y + i.h for i in placed) * ydpi) + 2)
    if right <= left or bottom <= top:
        raise ValueError("The artwork is completely outside the sheet.")
    # Column range as printed, aligned to the 64-pixel screen tile.
    x0 = (W - right if s.mirror else left) // 64 * 64
    x1 = min(W, W - left if s.mirror else right)
    width = x1 - x0
    u0 = W - x1 if s.mirror else x0
    for c in placed:
        c.x -= u0 / xdpi
    pad = int(round(s.white_choke_mm / 25.4 * ydpi)) + 1

    def source(r0, r1):
        a, b = max(0, r0 - pad), min(H, r1 + pad)
        rgba = render_rows(placed, xdpi, ydpi, width / xdpi, a, b)
        if s.mirror:
            rgba = rgba[:, ::-1]
        return {n: levels(np.ascontiguousarray(v[r0 - a:r1 - a]), n, r0, s.dot_mode)
                for n, v in separate(rgba, s, xdpi, ydpi).items()}

    with open(path, "wb") as fh:
        plan = make_plan(s)
        st = weave(fh, s, source, x0, width, top, bottom, sheet_w, sheet_h, plan,
                   progress, cancel)
    st["ml"] = _ink(st["dots"], plan, s)
    return st


def chart(kind, s, channels, path, progress=None, cancel=None):
    """Channel test prints. kind: 'purge' (solid bars) or 'steps' (10-100 % ramps)."""
    s = copy.copy(s)
    s.resolution = "720x360"      # the mode captured from the Epson driver
    xdpi, ydpi = s.dpi
    channels = [c for c in CHANNELS if c in channels]
    if not channels:
        raise ValueError("Choose at least one channel.")
    bar, gap = (0.6, 0.15) if kind == "purge" else (0.4, 0.12)
    wide = 6.0
    x0 = int(0.75 * xdpi) // 64 * 64
    width = int(wide * xdpi)
    top = int(0.5 * ydpi)
    bottom = top + int(round(len(channels) * (bar + gap) * ydpi))
    if kind == "purge":
        ramp = np.full(width, 0.8, np.float32)
    else:
        ramp = (np.arange(width) * 10 // width + 1).astype(np.float32) / 10

    def source(r0, r1):
        rows = np.arange(r0, r1) - top
        pitch = (bar + gap) * ydpi
        out = {}
        for i, c in enumerate(channels):
            on = (rows >= i * pitch) & (rows < i * pitch + bar * ydpi)
            out[c] = levels(on[:, None].astype(np.float32) * ramp[None, :], "K", r0, s.dot_mode)
        return out

    plan = make_plan(s, channels)
    sheet_w, _ = s.media_size()
    with open(path, "wb") as fh:
        st = weave(fh, s, source, x0, width, top, bottom, sheet_w, bottom / ydpi + 0.5,
                   plan, progress, cancel)
    st["ml"] = _ink(st["dots"], plan, s)
    return st


def feed_job(inches):
    """Advance film by a set length and release it."""
    parts = []
    _start_page(parts.append, Settings(), 13.0, max(inches, 0.5))
    _end_page(parts.append)
    return b"".join(parts)


# ------------------------------------------------------------------ decoder


def decode(data):
    """Replay a software-weaved job the way the printer would (for testing).

    Yields (head position, x, both in 1/1440 in, channel, levels array) as
    (y, channel, x, levels); y = 0 is one head height above the page.
    """
    names = {v: k for k, v in COLOR_CODES.items()}
    i, y, x = len(FLUSH) + len(EXIT_PACKET_MODE), 0, 0
    vu = hu = 1
    assert data[:i] == FLUSH + EXIT_PACKET_MODE
    while i < len(data):
        if data[i] in (0x0C, 0x0D):
            i += 1
            continue
        if data[i] != 0x1B:
            raise ValueError(f"unexpected byte {data[i]:#x} at {i}")
        c = data[i + 1:i + 2]
        if c == b"@":
            i += 2
        elif c in (b"U", b"\x19"):
            i += 3
        elif c == b"(":
            kind, n = data[i + 2:i + 3], struct.unpack_from("<H", data, i + 3)[0]
            body = data[i + 5:i + 5 + n]
            if kind == b"R":
                i = data.index(b"\x1b\0\0\0", i) + 4
                continue
            if kind == b"v":
                y += struct.unpack("<I", body)[0] * vu
            elif kind == b"$":
                x = struct.unpack("<I", body)[0] * hu
            elif kind == b"U":
                _, vu, hu, _ = struct.unpack("<BBBH", body)
            i += 5 + n
        elif c == b"i":
            ch = names[data[i + 2]]
            nb, nl = struct.unpack_from("<HH", data, i + 5)
            j, out = i + 9, bytearray()
            while len(out) < nb * nl:
                h = data[j]
                if h < 128:
                    out += data[j + 1:j + 2 + h]
                    j += h + 2
                else:
                    out += data[j + 1:j + 2] * (257 - h)
                    j += 2
            if len(out) != nb * nl:
                raise ValueError("raster block has the wrong length")
            b = np.frombuffer(bytes(out), np.uint8).reshape(nl, nb)
            lv = np.stack([(b >> 6) & 3, (b >> 4) & 3, (b >> 2) & 3, b & 3], -1)
            yield y, ch, x, lv.reshape(nl, nb * 4)
            i = j
        else:
            raise ValueError(f"unknown command {c!r} at {i}")


def remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass
