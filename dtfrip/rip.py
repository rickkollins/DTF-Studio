"""Turns a layout into an ESC/P2 print job, strip by strip."""

import numpy as np

from . import imaging
from .escp2 import EscP2Writer


class Cancelled(Exception):
    pass


def rip_to_file(items, settings, sheet_w_in, sheet_h_in, out_path,
                dot_size_code=0x10, drop_pl=(1.5, 4.0, 8.0),
                progress=None, cancel=None, strip_rows=96):
    """RIP the layout to an ESC/P2 .prn file.

    progress(fraction, message) is called periodically.
    cancel() -> bool aborts the job when it returns True.
    Returns a stats dict (bytes, ml of ink per channel, dots).
    """
    s = settings
    xdpi, ydpi = s.xdpi, s.ydpi
    H = int(round(sheet_h_in * ydpi))
    W = int(round(sheet_w_in * xdpi))
    choke_rows = int(round(s.white_choke_mm / 25.4 * ydpi)) + 1
    vols = np.array((0.0,) + tuple(drop_pl))
    dots = {k: np.zeros(4, np.int64) for k in ("C", "M", "Y", "K", "W")}

    # Rows that actually contain artwork, so empty film is skipped fast.
    spans = []
    for it in items:
        y0 = max(0, int(round(it.y * ydpi)))
        y1 = min(H, int(round((it.y + it.h) * ydpi)))
        if y1 > y0:
            spans.append((y0, y1))

    def row_has_art(r0, r1):
        return any(a < r1 and b > r0 for a, b in spans)

    with open(out_path, "wb") as fh:
        wr = EscP2Writer(fh, xdpi, ydpi, sheet_w_in, sheet_h_in,
                         unidirectional=s.unidirectional,
                         microweave=s.microweave,
                         dot_size_code=dot_size_code, compress=True, bits=2)
        wr.begin()
        for r0 in range(0, H, strip_rows):
            if cancel and cancel():
                raise Cancelled()
            r1 = min(H, r0 + strip_rows)
            if progress:
                progress(r0 / max(H, 1), f"Ripping row {r0} / {H}")
            if not row_has_art(r0, r1):
                continue
            m0, m1 = max(0, r0 - choke_rows), min(H, r1 + choke_rows)
            rgba = imaging.render_rows(items, xdpi, ydpi, sheet_w_in, m0, m1)
            if s.mirror:
                rgba = rgba[:, ::-1]
            seps = imaging.separate(rgba, s, xdpi, ydpi)
            packed = {}
            for name, cov in seps.items():
                cov = cov[r0 - m0:r0 - m0 + (r1 - r0)]
                lv = imaging.halftone(cov, name, r0, s.dot_mode)
                dots[name] += np.bincount(lv.ravel(), minlength=4)[:4]
                packed[name] = imaging.pack2(lv)
            for i in range(r1 - r0):
                ch = {}
                for name in ("K", "C", "M", "Y"):
                    if name in packed:
                        ch[name] = packed[name][i]
                if "W" in packed:
                    for slot in s.white_channels:
                        ch[slot] = packed["W"][i]
                wr.write_row(r0 + i, ch)
        wr.end()
        if progress:
            progress(1.0, "RIP complete")

    ml = {k: float((v * vols).sum() * 1e-9) for k, v in dots.items()}
    ml["W"] *= len(s.white_channels)
    return {"bytes": wr.bytes_written, "ml": ml, "width_px": W, "height_px": H}
