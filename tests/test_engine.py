"""Replays generated jobs and checks every dot lands once, in the right order."""
import os
import sys
import tempfile
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dtfrip.imaging import LayoutItem  # noqa: E402
from dtfstudio import engine as E  # noqa: E402


def art():
    yy, xx = np.mgrid[0:240, 0:300]
    a = np.zeros((240, 300, 4), np.uint8)
    a[..., 0], a[..., 1], a[..., 2] = xx * 255 // 300, yy * 255 // 240, 90
    a[..., 3] = (((xx - 150) / 150) ** 2 + ((yy - 120) / 120) ** 2 < 1) * 255
    it = LayoutItem("art.png", Image.fromarray(a))
    it.x, it.y, it.w, it.h = 1.0, 0.4, 0.8, 0.6
    return it


def replay(s, sheet=(4.0, 2.0)):
    """Return dot counts, level image and first/last pass per row, by channel."""
    path = os.path.join(tempfile.gettempdir(), "dtf_engine_test.prn")
    captured = {}
    real = E.levels

    def spy(cov, name, y0, mode):
        lv = real(cov, name, y0, mode)
        captured.setdefault(name, []).append((y0, lv))
        return lv
    E.levels = spy
    try:
        t = time.time()
        st = E.rip([art()], s, sheet[0], sheet[1], path)
        took = time.time() - t
    finally:
        E.levels = real
    data = open(path, "rb").read()
    os.remove(path)
    xdpi, ydpi = s.dpi
    H, W = int(5 * ydpi), int(sheet[0] * xdpi) + 64
    hits, lvl, when = {}, {}, {}
    pass_no, last_y, ys = 0, None, []
    for y, ch, x, lv in E.decode(data):
        if y != last_y:
            assert last_y is None or y > last_y, "film moved backwards"
            pass_no, last_y = pass_no + 1, y
            ys.append(y)
        if ch not in hits:
            hits[ch] = np.zeros((H, W), np.uint8)
            lvl[ch] = np.zeros((H, W), np.uint8)
            when[ch] = [np.full(H, 10 ** 6), np.full(H, -1)]
        row0 = round(y * ydpi / E.UNIT)     # 0 = one head height above the page
        hx = max(1, xdpi // s.head_dpi)
        col0 = x * xdpi // E.UNIT
        for j, line in enumerate(lv):
            on = np.flatnonzero(line)
            if on.size:
                r = row0 + j * ydpi // E.NOZZLE_DPI
                hits[ch][r, col0 + on * hx] += 1
                lvl[ch][r, col0 + on * hx] = line[on]
                when[ch][0][r] = min(when[ch][0][r], pass_no)
                when[ch][1][r] = max(when[ch][1][r], pass_no)
    want = {}
    for name, parts in captured.items():
        want[name] = np.concatenate([p for _, p in sorted(parts, key=lambda q: q[0])])
    return st, hits, lvl, when, want, took


def check(title, **kw):
    s = E.Settings()
    for k, v in kw.items():
        setattr(s, k, v)
    st, hits, lvl, when, want, took = replay(s)
    for src, slots in [(c, [c]) for c in "CMYK"] + [("W", s.slots)]:
        if src not in want:
            continue
        for ch in slots:
            full = s.white_layers if src == "W" else 1
            got = hits[ch]
            assert set(np.unique(got)) <= {0, full}, (title, ch, np.unique(got))
            # Same picture: crop both to the inked box and compare dot sizes.
            def box(a):
                r, c = np.flatnonzero(a.any(1)), np.flatnonzero(a.any(0))
                return a[r[0]:r[-1] + 1, c[0]:c[-1] + 1]
            assert np.array_equal(box(lvl[ch]), box(want[src])), (title, ch, "image differs")
    if s.print_mode == "color_white" and s.layer_order != "together":
        w0, w1 = when["LC"]
        c0 = np.minimum.reduce([when[c][0] for c in "CMYK"])
        c1 = np.maximum.reduce([when[c][1] for c in "CMYK"])
        both = (w1 >= 0) & (c1 >= 0)
        if s.layer_order == "color_first":
            assert (c1[both] < w0[both]).all(), (title, "white before color finished")
        else:
            assert (w1[both] < c0[both]).all(), (title, "color before white finished")
    cols = np.flatnonzero(np.any([h.any(0) for h in hits.values()], 0)) / s.dpi[0]
    lo, hi = (2.2, 3.0) if s.mirror else (1.0, 1.8)
    assert abs(cols[0] - lo) < 0.02 and abs(cols[-1] - hi) < 0.02, (title, cols[0], cols[-1])
    rows = np.flatnonzero(np.any([h.any(1) for h in hits.values()], 0)) / s.dpi[1]
    above = E.HEAD / E.NOZZLE_DPI
    assert abs(rows[0] - above - 0.4) < 0.02 and abs(rows[-1] - above - 1.0) < 0.02, (title, rows[0])
    print(f"OK  {title:34s} passes={st['passes']:<4d} {st['bytes'] / 1e6:.2f}MB {took:.1f}s")


if __name__ == "__main__":
    check("720x720", resolution="720x720", color_passes=1, white_passes=1)
    check("720x720 default")
    check("720x360", resolution="720x360")
    check("1440x720", resolution="1440x720")
    check("1440x1440", resolution="1440x1440")
    check("white first", layer_order="white_first")
    check("together", layer_order="together")
    check("4 color / 2 white x3", color_passes=4, white_layers=3)
    check("nozzles 11-80", nozzle_first=11, nozzle_last=80)
    check("360 dpi head", head_dpi=360, color_passes=4, white_passes=4)
    check("not mirrored, large dots", mirror=False, dot_mode="large")
    check("white only", print_mode="white")
    check("color only, one white slot", print_mode="color", white_slots="LC")

    s = E.Settings()
    out = os.path.join(tempfile.gettempdir(), "dtf_engine_test.prn")
    for kind in ("purge", "steps"):
        E.chart(kind, s, ["K", "LC"], out)
        assert {c for _, c, _, _ in E.decode(open(out, "rb").read())} == {"K", "LC"}
    # Setup must match the Epson driver's for the same mode.
    data = open(out, "rb").read()
    for cmd in ("1b2855050004040 2a005", "1b284404004038a014", "1b286d010041",
                "1b286502000021", "1b1931", "1b2869010000"):
        assert bytes.fromhex(cmd.replace(" ", "")) in data, cmd
    os.remove(out)
    print("OK  charts and driver-matched setup")
