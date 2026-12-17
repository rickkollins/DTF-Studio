"""ESC/P2 raster output for 6-channel Epson heads (L1390 / L1800 / L805).

The writer uses the printer's built-in microweave, so the host sends one
raster line per channel per row and advances the paper with ESC ( v.
Blank lines are skipped and every line is trimmed to its inked span,
which keeps job files small for DTF artwork on transparent backgrounds.
"""

import struct

import numpy as np

from .profiles import COLOR_CODES

# --------------------------------------------------------------------------
# PackBits (TIFF RLE) - vectorised with numpy so a full A3+ page is fast.
# --------------------------------------------------------------------------


def _split_tokens(tstart, tlen, tlit):
    """Split tokens longer than 128 bytes into <=128 byte chunks."""
    nchunks = (tlen + 127) // 128
    if np.all(nchunks == 1):
        return tstart, tlen, tlit
    rep_idx = np.repeat(np.arange(len(tlen)), nchunks)
    first = np.cumsum(nchunks) - nchunks
    k = np.arange(len(rep_idx)) - np.repeat(first, nchunks)
    cstart = tstart[rep_idx] + 128 * k
    clen = np.minimum(128, tlen[rep_idx] - 128 * k)
    clit = tlit[rep_idx]
    # A repeat chunk of length 1 (remainder) must become a literal.
    clit = clit | (clen < 2)
    return cstart, clen, clit


def packbits(data):
    """Encode bytes/np.uint8 array with PackBits. Returns bytes."""
    arr = np.frombuffer(bytes(data), dtype=np.uint8) if not isinstance(data, np.ndarray) else data
    n = arr.size
    if n == 0:
        return b""
    change = np.flatnonzero(arr[1:] != arr[:-1]) + 1
    starts = np.concatenate(([0], change))
    lengths = np.diff(np.concatenate((starts, [n])))
    isrep = lengths >= 3
    newtok = np.ones(len(starts), dtype=bool)
    newtok[1:] = isrep[1:] | isrep[:-1]
    idx = np.flatnonzero(newtok)
    tstart = starts[idx]
    tlen = np.add.reduceat(lengths, idx)
    tlit = ~isrep[idx]
    tstart, tlen, tlit = _split_tokens(tstart, tlen, tlit)

    outlen = 1 + np.where(tlit, tlen, 1)
    offs = np.cumsum(outlen) - outlen
    out = np.empty(int(outlen.sum()), dtype=np.uint8)
    header = np.where(tlit, tlen - 1, (257 - tlen) & 0xFF).astype(np.uint8)
    out[offs] = header
    rep = ~tlit
    out[offs[rep] + 1] = arr[tstart[rep]]
    if tlit.any():
        ls, ll, lo = tstart[tlit], tlen[tlit], offs[tlit]
        total = int(ll.sum())
        cum = np.cumsum(ll) - ll
        within = np.arange(total) - np.repeat(cum, ll)
        src = np.repeat(ls, ll) + within
        dst = np.repeat(lo + 1, ll) + within
        out[dst] = arr[src]
    return out.tobytes()


def unpackbits_rle(data, expected):
    """Decode PackBits (used by the job inspector and tests)."""
    out = bytearray()
    i = 0
    while len(out) < expected and i < len(data):
        h = data[i]
        i += 1
        if h < 128:
            out += data[i:i + h + 1]
            i += h + 1
        elif h > 128:
            out += bytes([data[i]]) * (257 - h)
            i += 1
    return bytes(out)


# --------------------------------------------------------------------------
# Command helpers
# --------------------------------------------------------------------------

EXIT_PACKET_MODE = b"\x00\x00\x00\x1b\x01@EJL 1284.4\n@EJL     \n"


def paren(letter, payload):
    return b"\x1b(" + letter.encode() + struct.pack("<H", len(payload)) + payload


def remote(*cmds):
    """Build a remote-mode block. cmds: (code, payload_bytes) tuples."""
    body = b"\x1b(R\x08\x00\x00REMOTE1"
    for code, payload in cmds:
        body += code.encode() + struct.pack("<H", len(payload)) + payload
    return body + b"\x1b\x00\x00\x00"


def nozzle_check_job():
    """Ask the printer to print its built-in nozzle-check pattern."""
    return (EXIT_PACKET_MODE + b"\x1b@" + b"\x1b@"
            + remote(("NC", b"\x00\x00")) + b"\x1b@")


def head_clean_job():
    """Run one standard head-cleaning cycle (all channels)."""
    return (EXIT_PACKET_MODE + b"\x1b@" + b"\x1b@"
            + remote(("CH", b"\x00\x00")) + b"\x1b@")


class EscP2Writer:
    """Streams an ESC/P2 job to a binary file-like object."""

    BASE = 2880

    def __init__(self, out, xdpi, ydpi, page_w_in, page_h_in,
                 unidirectional=True, microweave=True, dot_size_code=0x10,
                 compress=True, bits=2):
        self.out = out
        self.xdpi, self.ydpi = xdpi, ydpi
        self.page_w_in, self.page_h_in = page_w_in, page_h_in
        self.unidirectional = unidirectional
        self.microweave = microweave
        self.dot_size_code = dot_size_code
        self.compress = compress
        self.bits = bits
        self.cur_row = 0
        self.bytes_written = 0

    def _w(self, b):
        self.out.write(b)
        self.bytes_written += len(b)

    def begin(self):
        base = self.BASE
        pu = base // self.ydpi            # page/vertical unit = 1 row
        hu = base // self.xdpi            # horizontal unit = 1 pixel
        page_len = int(round(self.page_h_in * self.ydpi)) + 2 * self.ydpi
        page_w = int(round(self.page_w_in * self.xdpi))
        w = self._w
        w(EXIT_PACKET_MODE)
        w(b"\x1b@")
        w(remote(("JS", b"\x00\x00\x00\x00"), ("PM", b"\x00\x00")))
        w(b"\x1b@")
        w(paren("G", b"\x01"))                                    # graphics mode
        w(paren("U", struct.pack("<BBBH", pu, pu, hu, base)))     # units
        w(b"\x1bU" + (b"\x01" if self.unidirectional else b"\x00"))
        w(paren("K", b"\x00\x02"))                                # colour
        w(paren("i", b"\x01" if self.microweave else b"\x00"))    # printer weave
        w(paren("e", bytes([0x00, self.dot_size_code])))          # droplet mode
        w(paren("D", struct.pack("<HBB", 14400, 14400 // self.ydpi, 14400 // self.xdpi)))
        w(paren("C", struct.pack("<I", page_len)))                # page length
        w(paren("c", struct.pack("<II", 0, page_len)))            # top / bottom
        w(paren("S", struct.pack("<II", page_w, page_len)))       # paper size
        self.cur_row = 0

    def write_row(self, row, channels):
        """row: absolute row index. channels: {name: packed uint8 array}."""
        lines = []
        for name, data in channels.items():
            nz = np.flatnonzero(data)
            if nz.size == 0:
                continue
            first, last = int(nz[0]), int(nz[-1])
            lines.append((name, first, data[first:last + 1]))
        if not lines:
            return
        delta = row - self.cur_row
        if delta:
            self._w(paren("v", struct.pack("<I", delta)))
            self.cur_row = row
        ppb = 8 // self.bits
        for name, first, seg in lines:
            self._w(paren("$", struct.pack("<I", first * ppb)))
            payload = packbits(seg) if self.compress else seg.tobytes()
            self._w(b"\x1bi" + bytes([COLOR_CODES[name], 1 if self.compress else 0, self.bits])
                    + struct.pack("<HH", seg.size, 1) + payload)
            self._w(b"\r")

    def end(self):
        self._w(b"\x0c")
        self._w(b"\x1b@")
        self._w(remote(("LD", b""), ("JE", b"\x00")))


# --------------------------------------------------------------------------
# Job inspector (decodes a job back into rasters - used for verification)
# --------------------------------------------------------------------------


def parse_job(data):
    """Decode a job produced by EscP2Writer.

    Returns dict with 'settings' and 'lines': list of
    (row, colour_name, x_px, bits, raw_bytes).
    """
    names = {v: k for k, v in COLOR_CODES.items()}
    i, row, x = 0, 0, 0
    settings, lines = {}, []
    if data.startswith(EXIT_PACKET_MODE):
        i = len(EXIT_PACKET_MODE)
    n = len(data)
    while i < n:
        b = data[i]
        if b in (0x0d, 0x0c):
            i += 1
            continue
        if b != 0x1b:
            raise ValueError(f"unexpected byte {b:#x} at {i}")
        c = data[i + 1]
        if c == ord("@"):
            i += 2
        elif c == ord("U"):
            settings["unidirectional"] = data[i + 2] == 1
            i += 3
        elif c == ord("("):
            letter = chr(data[i + 2])
            ln = struct.unpack_from("<H", data, i + 3)[0]
            payload = data[i + 5:i + 5 + ln]
            if letter == "R":
                end = data.index(b"\x1b\x00\x00\x00", i)
                settings.setdefault("remote", []).append(data[i + 5 + 8:end])
                i = end + 4
                continue
            if letter == "v":
                row += struct.unpack("<I", payload)[0]
            elif letter == "$":
                x = struct.unpack("<I", payload)[0]
            elif letter == "U":
                settings["units"] = struct.unpack("<BBBH", payload)
            elif letter == "D":
                settings["raster"] = struct.unpack("<HBB", payload)
            elif letter == "i":
                settings["microweave"] = payload[0]
            elif letter == "e":
                settings["dot_size"] = payload[1]
            i += 5 + ln
        elif c == ord("i"):
            color, comp, bits = data[i + 2], data[i + 3], data[i + 4]
            nbytes, nlines = struct.unpack_from("<HH", data, i + 5)
            j = i + 9
            if comp == 1:
                out = bytearray()
                while len(out) < nbytes * nlines:
                    h = data[j]
                    j += 1
                    if h < 128:
                        out += data[j:j + h + 1]
                        j += h + 1
                    elif h > 128:
                        out += bytes([data[j]]) * (257 - h)
                        j += 1
                raw = bytes(out)
            else:
                raw = data[j:j + nbytes * nlines]
                j += nbytes * nlines
            lines.append((row, names.get(color, hex(color)), x, bits, raw))
            i = j
        else:
            raise ValueError(f"unknown ESC {c:#x} at {i}")
    return {"settings": settings, "lines": lines}
