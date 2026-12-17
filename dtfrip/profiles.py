"""Printer and media profiles.

A DTF-converted Epson L1390 / L1800 keeps the stock 6-channel head
(K, C, M, Y, LC, LM).  The usual conversion fills the LC and LM tanks with
white ink, so the RIP prints colour on K/C/M/Y and routes the white layer to
the LC and LM channels.
"""

# ESC/P2 colour codes used in the "ESC i" raster command.
COLOR_CODES = {
    "K": 0x00,
    "M": 0x01,
    "C": 0x02,
    "Y": 0x04,
    "LM": 0x11,
    "LC": 0x12,
}

PRINTERS = {
    "Epson L1390 (DTF)": {
        "max_width_in": 13.0,      # A3+ carriage
        "resolutions": [(1440, 720), (1440, 1440), (720, 720)],
        "default_resolution": (1440, 720),
        "white_slots": ["LC", "LM"],
        # Approximate droplet volumes in picolitres (small, medium, large).
        "drop_pl": (1.5, 4.0, 8.0),
        "dot_size_code": 0x10,     # variable-droplet mode
    },
    "Epson L1800 (DTF)": {
        "max_width_in": 13.0,
        "resolutions": [(1440, 720), (1440, 1440), (720, 720)],
        "default_resolution": (1440, 720),
        "white_slots": ["LC", "LM"],
        "drop_pl": (1.5, 4.0, 8.0),
        "dot_size_code": 0x10,
    },
    "Epson L805 / L800 (DTF)": {
        "max_width_in": 8.5,       # A4 carriage
        "resolutions": [(1440, 720), (1440, 1440), (720, 720)],
        "default_resolution": (1440, 720),
        "white_slots": ["LC", "LM"],
        "drop_pl": (1.5, 4.0, 8.0),
        "dot_size_code": 0x10,
    },
}

# Media presets: (width_in, length_in). length None = roll / auto length.
MEDIA = {
    "A3+ sheet 13 x 19 in": (13.0, 19.0),
    "A3 sheet 11.7 x 16.5 in": (11.69, 16.54),
    "13 in roll (auto length)": (13.0, None),
    "12 in roll (auto length)": (12.0, None),
    "A4 sheet 8.3 x 11.7 in": (8.27, 11.69),
    "Letter 8.5 x 11 in": (8.5, 11.0),
}

WHITE_CHANNEL_OPTIONS = {
    "LC + LM (both white tanks)": ["LC", "LM"],
    "LC only": ["LC"],
    "LM only": ["LM"],
}

APP_NAME = "DTF Studio RIP"
APP_VERSION = "1.0.0"
