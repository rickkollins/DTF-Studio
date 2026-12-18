"""DTF Studio 2 main window."""

import copy
import json
import os
import sys
import tempfile
import threading
import time

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog, QFileDialog,
                               QFrame, QGridLayout, QHBoxLayout, QListWidget, QListWidgetItem,
                               QMainWindow, QMenuBar, QMessageBox, QProgressBar, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget)

from dtfrip.imaging import LayoutItem, auto_arrange

from . import engine, spool
from .canvas import Canvas
from .widgets import (BAD, GOOD, INK, LOW, MUTED, QSS, TANKS, WHITE_EDGE, WHITE_INK, Combo,
                      InkGauge, RailButton, Segmented, SliderRow, Spin, Switch, about, button,
                      fmt_time, icon, label, rule, tank_name)

NAME = "DTF Studio"
CONFIG = os.path.join(os.path.expanduser("~"), ".dtf_studio2.json")
IMAGES = "Artwork (*.png *.tif *.tiff *.jpg *.jpeg *.bmp *.webp)"
HERE = os.path.dirname(os.path.abspath(__file__))
CLEAN_ML = 0.25          # ink one head cleaning draws from each channel, estimated

PRESETS = {
    "Dark garment, production": dict(
        resolution="720x720", color_passes=2, white_passes=2, white_layers=1,
        print_mode="color_white", layer_order="color_first", white_density=100.0,
        white_choke_mm=0.15, knockout="none", unidirectional=True),
    "Dark garment, heavy white": dict(
        resolution="720x720", color_passes=2, white_passes=2, white_layers=2,
        print_mode="color_white", layer_order="color_first", white_density=100.0,
        white_choke_mm=0.2, knockout="none", unidirectional=True),
    "Black shirt, soft feel": dict(
        resolution="720x720", color_passes=2, white_passes=2, white_layers=1,
        print_mode="color_white", layer_order="color_first", white_density=90.0,
        white_choke_mm=0.2, knockout="transparent", knockout_threshold=12.0,
        unidirectional=True),
    "Fine detail": dict(
        resolution="1440x720", color_passes=2, white_passes=2, white_layers=1,
        print_mode="color_white", layer_order="color_first", white_density=100.0,
        white_choke_mm=0.1, knockout="none", color_density=100.0, unidirectional=True),
    "Quick draft": dict(
        resolution="720x360", color_passes=1, white_passes=1, white_layers=1,
        print_mode="color_white", layer_order="color_first", white_density=100.0,
        white_choke_mm=0.15, unidirectional=False),
}


class Bus(QObject):
    progress = Signal(float, str)
    sent = Signal(object)
    done = Signal(str)
    failed = Signal(str)


class Panel(QScrollArea):
    """One settings page. Controls bind themselves to a Settings field."""

    def __init__(self, win, title, intro=None):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        self.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(20, 18, 18, 24)
        self.lay.setSpacing(8)
        self.lay.addWidget(label(title, "panelTitle"))
        if intro:
            self.lay.addWidget(label(intro, "muted", True))

    def section(self, text):
        self.lay.addSpacing(6)
        self.lay.addWidget(rule())
        self.lay.addWidget(label(text, "section"))

    def note(self, text, name="muted"):
        l = label(text, name, True)
        self.lay.addWidget(l)
        return l

    def add(self, w):
        self.lay.addWidget(w)
        return w

    def row(self, text, w, width=118):
        h = QHBoxLayout()
        l = label(text)
        l.setFixedWidth(width)
        l.setWordWrap(True)
        w.setAccessibleName(text)
        h.addWidget(l)
        h.addWidget(w, 1)
        self.lay.addLayout(h)
        return w

    def buttons(self, *bs):
        h = QHBoxLayout()
        h.setSpacing(8)
        for b in bs:
            h.addWidget(b, 1)
        self.lay.addLayout(h)

    def _bind(self, key, w, sig):
        sig.connect(lambda v: self.win.set_value(key, v))
        self.win.bound.append((key, w))
        return w

    def combo(self, key, text, options):
        w = Combo(options)
        self.row(text, w)
        return self._bind(key, w, w.picked)

    def segment(self, key, text, options):
        if text:
            self.lay.addWidget(label(text))
        w = self.add(Segmented(options))
        return self._bind(key, w, w.picked)

    def slider(self, key, text, lo, hi, decimals=0, suffix="", color=None):
        w = self.add(SliderRow(text, lo, hi, decimals, suffix, color))
        return self._bind(key, w, w.changed)

    def switch(self, key, text):
        h = QHBoxLayout()
        h.addWidget(label(text), 1)
        w = Switch(text)
        w.set_value = w.setChecked
        h.addWidget(w)
        self.lay.addLayout(h)
        return self._bind(key, w, w.toggled)

    def end(self):
        self.lay.addStretch(1)
        return self


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.s = engine.Settings()
        self.items, self.bound = [], []
        self.undo_stack, self.redo_stack = [], []
        self.queue_name, self.layout_path = "", None
        self.cancelled, self.worker = False, None
        self.loading = False
        self.ink = {"tank_ml": 20.0, "used": {}}
        self.time_factor = 1.0
        self.printing, self.est_s, self.rip_t0 = None, 0.0, 0.0
        self.bus = Bus()
        self.bus.progress.connect(self._on_progress)
        self.bus.sent.connect(self._on_sent)
        self.bus.done.connect(self._on_done)
        self.bus.failed.connect(self._on_failed)
        self.setWindowTitle(NAME)
        self.setWindowIcon(QIcon(os.path.join(HERE, "..", "dtfrip", "app_icon.png")))
        self.resize(1480, 920)
        self.setMinimumSize(1040, 640)
        self._load_config()
        self._build()
        self.refresh_queues()
        self.sync_controls()
        self.timer = QTimer(self, singleShot=True, interval=180)
        self.timer.timeout.connect(self.refresh_preview)
        self.poll = QTimer(self, interval=3000)
        self.poll.timeout.connect(self.refresh_status)
        self.poll.start()
        self.tick = QTimer(self, interval=1000)
        self.tick.timeout.connect(self._tick)
        self.refresh_status()
        self.show_ink()
        self.items_changed()
        self.settings_changed()
        self.canvas.setFocus()

    # -------------------------------------------------------------- layout

    def _build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._header())
        mid = QHBoxLayout()
        mid.setSpacing(0)
        v.addLayout(mid, 1)
        v.addWidget(self._footer())

        self.canvas = Canvas()
        self.canvas.edit_started.connect(self.snapshot)
        self.canvas.edited.connect(self._canvas_edited)
        self.canvas.selected.connect(self.show_selection)
        self.canvas.dropped.connect(self.import_art)

        pages = [("Layout", "layout", self._page_layout), ("White", "white", self._page_white),
                 ("Color", "color", self._page_color), ("Printer", "printer", self._page_printer),
                 ("Head", "head", self._page_head), ("Care", "care", self._page_care),
                 ("Jobs", "jobs", self._page_jobs)]
        rail = QFrame(objectName="rail")
        rail.setFixedWidth(80)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(4, 12, 4, 12)
        rl.setSpacing(4)
        self.stack = QStackedWidget()
        self.rail = QButtonGroup(self)
        for i, (text, glyph, make) in enumerate(pages):
            b = RailButton(text, glyph)
            b.setToolTip(f"{text}  (Ctrl+{i + 1})")
            self.rail.addButton(b, i)
            rl.addWidget(b)
            self.stack.addWidget(make())
        rl.addStretch(1)
        self.rail.idClicked.connect(self.stack.setCurrentIndex)
        self.rail.button(0).setChecked(True)
        panel = QFrame(objectName="panel")
        panel.setFixedWidth(364)
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.stack)
        mid.addWidget(rail)
        mid.addWidget(panel)

        right = QVBoxLayout()
        right.setSpacing(0)
        bar = QFrame(objectName="root")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 9, 14, 9)
        bl.setSpacing(7)
        self.views = Segmented([("art", "Artwork"), ("color", "Color layer"),
                                ("white", "White layer"), ("garment", "On dark shirt")])
        self.views.setFixedWidth(430)
        self.views.set_value("art")
        self.views.picked.connect(self.set_view)
        bl.addWidget(self.views)
        bl.addStretch(1)
        for ic, tip, fn in (("rotate", "Rotate 90°", self.rotate), ("flip", "Flip", self.flip),
                            ("copy", "Duplicate", self.duplicate),
                            ("arrange", "Auto arrange", self.arrange),
                            ("delete", "Delete", self.delete), ("fit", "Fit film to window",
                                                                self.canvas.fit)):
            bl.addWidget(button("", fn, ic, "tool", tip))
        right.addWidget(bar)
        right.addWidget(self.canvas, 1)
        mid.addLayout(right, 1)
        self._menus()

    def _header(self):
        f = QFrame(objectName="header")
        f.setFixedHeight(58)
        h = QHBoxLayout(f)
        h.setContentsMargins(18, 0, 16, 0)
        h.setSpacing(10)
        h.addWidget(label(NAME, "brand"))
        self.menu = QMenuBar()
        self.menu.setNativeMenuBar(False)
        self.menu.setFixedHeight(36)
        h.addWidget(self.menu, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addStretch(1)
        self.dot = label("●")
        h.addWidget(self.dot)
        self.status = label("")
        h.addWidget(self.status)
        self.queue_top = Combo()
        self.queue_top.setFixedWidth(230)
        self.queue_top.setAccessibleName("Printer")
        self.queue_top.setToolTip("Printer that receives the job")
        self.queue_top.picked.connect(self.choose_queue)
        h.addWidget(self.queue_top)
        h.addSpacing(6)
        self.b_file = button("Save RIP file", self.rip_to_file)
        self.b_print = button("Print", self.print_job, "printer", "primary")
        h.addWidget(self.b_file)
        h.addWidget(self.b_print)
        return f

    def _footer(self):
        f = QFrame(objectName="footer")
        f.setFixedHeight(40)
        h = QHBoxLayout(f)
        h.setContentsMargins(18, 0, 16, 0)
        h.setSpacing(14)
        self.msg = label("Ready", "muted")
        h.addWidget(self.msg)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setFixedWidth(260)
        self.bar.hide()
        h.addWidget(self.bar)
        self.b_cancel = button("Cancel", self.cancel)
        self.b_cancel.setStyleSheet("padding: 3px 10px;")
        self.b_cancel.hide()
        h.addWidget(self.b_cancel)
        h.addStretch(1)
        self.eta = label("", "section")
        self.eta.setStyleSheet("padding-top: 0;")
        self.eta.hide()
        h.addWidget(self.eta)
        self.facts = label("", "muted")
        h.addWidget(self.facts)
        self.gauge = InkGauge()
        self.gauge.clicked.connect(self.open_ink)
        h.addWidget(self.gauge)
        return f

    def _menus(self):
        def menu(title, entries):
            m = self.menu.addMenu(title)
            m.setWindowFlag(Qt.WindowType.FramelessWindowHint)
            m.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint)
            m.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            for e in entries:
                if e is None:
                    m.addSeparator()
                    continue
                text, fn, key, ic = (e + (None, None))[:4]
                a = QAction(text, self)
                if ic:
                    a.setIcon(icon(ic))
                if key:
                    a.setShortcut(QKeySequence(key))
                a.triggered.connect(lambda *_, f=fn: f())
                m.addAction(a)
            return m
        menu("File", [
            ("New layout", self.new_layout, "Ctrl+N", "file"),
            ("Open layout…", self.open_layout, "Ctrl+O", "open"),
            ("Save layout", self.save_layout, "Ctrl+S", "save"), None,
            ("Import artwork…", self.import_art, "Ctrl+I", "add"), None,
            ("Save RIP file…", self.rip_to_file, "Ctrl+E"),
            ("Print…", self.print_job, "Ctrl+P", "printer"), None,
            ("Exit", self.close)])
        menu("Edit", [
            ("Undo", self.undo, "Ctrl+Z", "undo"), ("Redo", self.redo, "Ctrl+Y", "redo"), None,
            ("Select all", self.select_all, "Ctrl+A"),
            ("Duplicate", self.duplicate, "Ctrl+D", "copy"),
            ("Delete", self.delete, "Del", "delete")])
        menu("Arrange", [
            ("Rotate 90°", self.rotate, "Ctrl+R", "rotate"), ("Flip", self.flip, None, "flip"),
            ("Center on film", self.center, None, "center"), None,
            ("Auto arrange", self.arrange, "Ctrl+G", "arrange"),
            ("Fill sheet with copies", self.fill_sheet)])
        menu("View", [
            ("Artwork", lambda: self.set_view("art"), "F2"),
            ("Color layer", lambda: self.set_view("color"), "F3"),
            ("White layer", lambda: self.set_view("white"), "F4"),
            ("On dark shirt", lambda: self.set_view("garment"), "F5"), None,
            ("Fit film to window", self.canvas.fit, "Ctrl+0", "fit")])
        menu("Presets", [(n, lambda d=d: self.apply_preset(d)) for n, d in PRESETS.items()]
             + [None, ("Open preset…", self.load_preset, None, "open"),
                ("Save preset…", self.save_preset, None, "save"),
                ("Reset all settings", self.reset)])
        menu("Printer", [
            ("Nozzle check", self.nozzle_check, None, "check"),
            ("Clean print head…", self.clean, None, "clean"), None,
            ("Windows driver preferences…", lambda: self.driver("preferences"), None, "settings"),
            ("Printer properties…", lambda: self.driver("properties")),
            ("Windows print queue…", lambda: self.driver("queue")), None,
            ("Send saved RIP file…", self.send_file),
            ("Refresh printers", self.refresh_queues, None, "refresh")])
        menu("Help", [("Getting started", self.help, "F1", "info")])
        for i in range(self.stack.count()):
            a = QAction(self)
            a.setShortcut(QKeySequence(f"Ctrl+{i + 1}"))
            a.triggered.connect(lambda *_, n=i: (self.rail.button(n).setChecked(True),
                                                 self.stack.setCurrentIndex(n)))
            self.addAction(a)

    # --------------------------------------------------------------- pages

    def _page_layout(self):
        p = Panel(self, "Layout")
        p.buttons(button("Import artwork", self.import_art, "add"))
        p.section("Film")
        p.combo("media", "Size", [(m, m) for m in engine.MEDIA])
        self.custom = QWidget()
        g = QHBoxLayout(self.custom)
        g.setContentsMargins(0, 0, 0, 0)
        for key, text, hi in (("custom_w", "Width", 13), ("custom_h", "Length", 200)):
            w = Spin(2, hi, 2, " in", 0.25)
            w.setAccessibleName(text)
            w.set_value = w.setValue
            g.addWidget(label(text))
            g.addWidget(w, 1)
            p._bind(key, w, w.valueChanged)
        p.add(self.custom)
        p.switch("mirror", "Mirror for film transfer")
        p.section("Selected artwork")
        self.sel_note = p.note("Select artwork on the film to edit it.")
        self.sel = QWidget()
        g = QGridLayout(self.sel)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(8)
        self.geo = {}
        for i, (k, text) in enumerate((("x", "X"), ("y", "Y"), ("w", "Width"), ("h", "Height"))):
            sp = Spin(0.1 if k in "wh" else -50, 200, 2, " in", 0.1)
            sp.setAccessibleName(text)
            sp.valueChanged.connect(lambda v, k=k: self.set_geometry(k, v))
            self.geo[k] = sp
            g.addWidget(label(text), i // 2, (i % 2) * 2)
            g.addWidget(sp, i // 2, (i % 2) * 2 + 1)
        p.add(self.sel)
        self.dpi_note = p.note("", "muted")
        p.buttons(button("Center", self.center, "center"),
                  button("Rotate", self.rotate, "rotate"), button("Flip", self.flip, "flip"))
        p.section("Gang sheet")
        h = QHBoxLayout()
        self.copies = Spin(1, 200)
        self.copies.setValue(5)
        self.copies.setAccessibleName("Copies to add")
        h.addWidget(self.copies, 1)
        h.addWidget(button("Add copies", self.add_copies, "copy"), 2)
        p.lay.addLayout(h)
        p.buttons(button("Fill sheet", self.fill_sheet), button("Auto arrange", self.arrange))
        p.section("Artwork on film")
        self.list = QListWidget()
        self.list.setMinimumHeight(140)
        self.list.setAccessibleName("Artwork on film")
        self.list.itemClicked.connect(self._list_clicked)
        p.add(self.list)
        return p.end()

    def _page_white(self):
        p = Panel(self, "White underbase")
        p.segment("print_mode", None, [("color_white", "Color + white"), ("color", "Color"),
                                       ("white", "White")])
        p.section("Amount")
        p.slider("white_density", "White density", 0, 100, 0, " %")
        p.slider("white_layers", "White layers", 1, 3)
        p.note("Each layer is a complete extra coat. Two or three coats suit dark shirts but "
               "print more slowly.")
        p.combo("white_source", "Build from", [("solid", "Solid under artwork"),
                                               ("alpha", "Artwork transparency"),
                                               ("luminance", "Less under dark colors")])
        p.section("Edges")
        p.slider("white_choke_mm", "Choke", 0, 1, 2, " mm")
        p.note("Pulls white in from the edge so it doesn't show around the print.")
        p.slider("alpha_threshold", "Ignore haze below", 0, 60, 0, " %")
        p.section("Black in the artwork")
        p.segment("knockout", None, [("none", "Print"), ("white", "No white"),
                                     ("transparent", "Use shirt")])
        p.note("“No white” keeps black ink only. “Use shirt” prints nothing there, for "
               "black shirts.")
        p.slider("knockout_threshold", "Treat as black below", 1, 50, 0, " %")
        p.section("Files without transparency")
        p.switch("remove_white_bg", "Remove white background")
        p.slider("white_bg_tolerance", "Tolerance", 0, 30, 0, " %")
        return p.end()

    def _page_color(self):
        p = Panel(self, "Color")
        p.section("Adjust artwork")
        for k, t, lo, hi, d in (("brightness", "Brightness", -100, 100, 0),
                                ("contrast", "Contrast", -100, 100, 0),
                                ("saturation", "Saturation", -100, 100, 0),
                                ("gamma", "Gamma", 0.4, 2.5, 2), ("hue", "Hue", -180, 180, 0)):
            p.slider(k, t, lo, hi, d)
        p.section("Ink")
        p.slider("color_density", "Color density", 10, 100, 0, " %")
        p.slider("ink_limit", "Total ink limit", 100, 400, 0, " %")
        p.section("Channel limits")
        names = {"C": "Cyan", "M": "Magenta", "Y": "Yellow", "K": "Black"}
        for c, n in names.items():
            p.slider("limit_" + c, n, 0, 100, 0, " %", INK[c])
        p.section("Channel tone")
        p.note("Raises or lowers midtones without changing solid areas.")
        for c, n in names.items():
            p.slider("tone_" + c, n, 0.4, 2, 2, "", INK[c])
        p.section("Color profile")
        self.icc = p.note("")
        p.buttons(button("Choose ICC profile", self.choose_icc, "open"),
                  button("Remove", self.clear_icc))
        p.combo("intent", "Rendering", [(0, "Perceptual"), (1, "Relative colorimetric"),
                                        (2, "Saturation"), (3, "Absolute colorimetric")])
        p.switch("black_point", "Black point compensation")
        p.section("Black generation")
        p.note("Used when no ICC profile is loaded.")
        p.slider("gcr", "Black amount", 0, 100, 0, " %")
        p.slider("black_start", "Black starts at", 0, 90, 0, " %")
        return p.end()

    def _page_printer(self):
        p = Panel(self, "Printer")
        p.section("Connection")
        self.queue = p.row("Printer", Combo())
        self.queue.picked.connect(self.choose_queue)
        self.conn = p.note("")
        p.combo("white_slots", "White ink is in", [("LC+LM", "Light cyan + light magenta"),
                                                   ("LC", "Light cyan only"),
                                                   ("LM", "Light magenta only")])
        p.section("Quality")
        p.segment("resolution", "Resolution", [("720x360", "720 × 360"),
                                               ("720x720", "720 × 720"),
                                               ("1440x720", "1440 × 720")])
        p.note("720 × 360 matches the Epson driver and is the safest first test.")
        p.segment("dot_mode", "Droplet size", [("variable", "Mixed"), ("small", "Small"),
                                               ("medium", "Medium"), ("large", "Large")])
        p.section("Position")
        p.slider("x_offset_mm", "Shift across film", -30, 30, 1, " mm")
        p.slider("y_offset_mm", "Shift along film", 0, 100, 1, " mm")
        p.section("Windows driver")
        p.note("RIP jobs skip the Epson driver's color handling. Its own tools, such as head "
               "alignment, are still available here.")
        p.buttons(button("Driver preferences", lambda: self.driver("preferences")),
                  button("Properties", lambda: self.driver("properties")))
        return p.end()

    def _page_head(self):
        p = Panel(self, "Head and passes")
        self.plan = p.note("")
        p.section("Layer order")
        p.combo("layer_order", "Print", [("color_first", "Color, then white (film)"),
                                         ("white_first", "White, then color (direct)"),
                                         ("together", "Both at once (fastest)")])
        p.section("Passes")
        p.combo("color_passes", "Color passes", [(1, "1"), (2, "2"), (4, "4"), (8, "8")])
        p.combo("white_passes", "White passes", [(1, "1"), (2, "2"), (4, "4"), (8, "8")])
        p.note("More passes hide banding and take longer. The ink amount stays the same.")
        p.switch("unidirectional", "Print in one direction")
        p.section("Nozzles in use")
        p.slider("nozzle_first", "First nozzle", 1, 89)
        p.slider("nozzle_last", "Last nozzle", 2, 90)
        p.note("Skip damaged nozzles at either end of the head.")
        p.section("Film feed")
        p.slider("feed_comp", "Feed correction", -2, 2, 2, " %")
        p.note("Raise it if bands overlap as dark lines. Lower it if there are gaps.")
        p.section("Advanced")
        p.combo("head_dpi", "Dots per sweep", [(360, "360 per inch"), (720, "720 per inch")])
        p.combo("droplet_code", "Droplet set", [(0x21, "Epson driver (21h)"),
                                                (0x10, "Untested (10h)"),
                                                (0x11, "Untested (11h)"),
                                                (0x12, "Untested (12h)")])
        p.note("The Epson driver uses 720 per inch and 21h on this printer. Change these only "
               "for experiments.")
        return p.end()

    def _page_care(self):
        p = Panel(self, "Printer care")
        p.section("Ink levels")
        self.tank_rows = {}
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        for i, (ch, name, color) in enumerate(TANKS):
            n = label(name)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setAccessibleName(f"{name} ink level")
            amount = label("", "muted")
            amount.setMinimumWidth(112)
            amount.setAlignment(Qt.AlignmentFlag.AlignRight)
            refill = button("Refilled", lambda c=ch: self.refill([c]),
                            tip=f"Mark the {name.lower()} tank as full")
            refill.setStyleSheet("padding: 3px 8px;")
            g.addWidget(n, i * 2, 0, 1, 2)
            g.addWidget(amount, i * 2, 2, Qt.AlignmentFlag.AlignRight)
            g.addWidget(bar, i * 2 + 1, 0, 1, 2)
            g.addWidget(refill, i * 2, 3, 2, 1)
            self.tank_rows[ch] = (n, bar, amount, color)
        g.setColumnStretch(1, 1)
        p.lay.addLayout(g)
        self.tank = Spin(1, 500, 1, " ml", 1)
        self.tank.setValue(self.ink["tank_ml"])
        self.tank.valueChanged.connect(self.set_tank)
        p.row("Tank size", self.tank)
        p.buttons(button("All tanks refilled", lambda: self.refill([c for c, *_ in TANKS])))
        p.note("Levels are estimated from what DTF Studio sends to the printer, plus a little "
               "for each head cleaning. Refillable cartridges don't report real levels, so "
               "click Refilled whenever you top up a tank.")
        p.section("Print head")
        p.buttons(button("Nozzle check", self.nozzle_check, "check"),
                  button("Clean head", self.clean, "clean"))
        p.note("Check nozzles before each session. Cleaning uses ink from every channel.")
        p.section("Channel test")
        g = QGridLayout()
        self.ch = {}
        for i, (c, n) in enumerate((("K", "Black"), ("C", "Cyan"), ("M", "Magenta"),
                                    ("Y", "Yellow"), ("LC", "Light cyan"),
                                    ("LM", "Light magenta"))):
            b = QCheckBox(n)
            b.setChecked(True)
            self.ch[c] = b
            g.addWidget(b, i // 2, i % 2)
        p.lay.addLayout(g)
        p.buttons(button("Print solid bars", lambda: self.print_chart("purge")),
                  button("Print 10–100 % steps", lambda: self.print_chart("steps")))
        p.note("Solid bars pull fresh ink through chosen channels. Steps show where a channel "
               "stops getting darker, which is its best limit.")
        p.section("Film")
        h = QHBoxLayout()
        self.feed = Spin(0.5, 24, 1, " in", 0.5)
        self.feed.setValue(2)
        self.feed.setAccessibleName("Feed length")
        h.addWidget(self.feed, 1)
        h.addWidget(button("Feed film", self.feed_film), 2)
        p.lay.addLayout(h)
        p.section("White ink")
        p.note("White settles quickly. Shake or stir it daily, and run a nozzle check if the "
               "printer has been idle for more than a day.")
        return p.end()

    def _page_jobs(self):
        p = Panel(self, "Jobs")
        p.section("Waiting at the printer")
        self.jobs = QListWidget()
        self.jobs.setAccessibleName("Print queue")
        self.jobs.setMinimumHeight(170)
        p.add(self.jobs)
        p.buttons(button("Pause", lambda: self.job_command("pause"), "pause"),
                  button("Resume", lambda: self.job_command("resume"), "play"),
                  button("Cancel", lambda: self.job_command("cancel"), "cancel"))
        p.section("This session")
        self.history = QListWidget()
        self.history.setWordWrap(True)
        self.history.setAccessibleName("Job history")
        self.history.setMinimumHeight(200)
        p.add(self.history)
        p.buttons(button("Send saved RIP file", self.send_file, "file"))
        return p.end()

    # ------------------------------------------------------------ settings

    def set_value(self, key, v):
        if self.loading:
            return
        old = getattr(self.s, key)
        if isinstance(old, int) and not isinstance(old, bool):
            v = int(round(v))
        setattr(self.s, key, v)
        if key in ("media", "custom_w", "custom_h"):
            self.items_changed(rebuild=False)
        self.settings_changed()

    def settings_changed(self):
        self.custom.setVisible(self.s.media == "Custom")
        self.icc.setText(os.path.basename(self.s.icc_profile) or
                         "None. The built-in CMYK conversion is used.")
        self.describe_plan()
        if hasattr(self, "tick"):
            self.show_ink()
        self.timer.start()

    def sync_controls(self):
        self.loading = True
        for key, w in self.bound:
            w.set_value(getattr(self.s, key))
        self.loading = False
        if hasattr(self, "timer"):
            self.items_changed(rebuild=False)
            self.settings_changed()

    def apply_preset(self, d):
        self.s.update(d)
        self.sync_controls()
        self.say("Preset applied")

    def reset(self):
        media, slots = self.s.media, self.s.white_slots
        self.s = engine.Settings(media=media, white_slots=slots)
        self.sync_controls()
        self.say("Settings reset")

    def load_preset(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open preset", "", "Preset (*.dtfset)")
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
                if not isinstance(d, dict):
                    raise ValueError("not a preset")
            except (OSError, ValueError) as ex:
                return self.error("Couldn't open this preset", ex)
            self.apply_preset(d)

    def save_preset(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save preset", "", "Preset (*.dtfset)")
        if path:
            self._write_json(path, self.s.to_dict(), "Preset saved")

    def _write_json(self, path, data, done):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError as ex:
            self.error("Couldn't save the file", ex)
            return False
        self.say(done)
        return True

    def choose_icc(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose CMYK profile", "",
                                              "ICC profile (*.icc *.icm)")
        if path:
            try:
                engine.check_icc(path)
            except Exception as ex:
                return self.error("This profile can't be used", ex)
            self.s.icc_profile = path
            self.settings_changed()

    def clear_icc(self):
        self.s.icc_profile = ""
        self.settings_changed()

    def describe_plan(self):
        try:
            i = engine.plan_summary(self.s, self.sheet()[1])
            t = (f"Up to {i['passes']} head sweeps for this film length, moving "
                 f"{i['advance'] * 25.4:.2f} mm each.")
            self.plan.setObjectName("muted")
        except ValueError as ex:
            t = str(ex)
            self.plan.setObjectName("warn")
        self.plan.setText(t)
        self.plan.style().polish(self.plan)

    # ------------------------------------------------------------- artwork

    def sheet(self):
        w, h = self.s.media_size()
        if h is None:
            h = max([i.y + i.h for i in self.items], default=11.75) + 0.25
            h = max(h, 4.0)
        return w, h

    def snapshot(self):
        self.undo_stack.append([copy.copy(i) for i in self.items])
        del self.undo_stack[:-60]
        self.redo_stack.clear()

    def _swap(self, a, b):
        if a:
            b.append([copy.copy(i) for i in self.items])
            self.items = a.pop()
            self.items_changed()

    def undo(self):
        self._swap(self.undo_stack, self.redo_stack)

    def redo(self):
        self._swap(self.redo_stack, self.undo_stack)

    def items_changed(self, rebuild=True, chosen=()):
        self.canvas.set_sheet(*self.sheet())
        if rebuild:
            self.canvas.set_items(self.items, chosen)
            self.list.clear()
            for i in self.items:
                q = QListWidgetItem(f"{i.name}   {i.w:.2f} × {i.h:.2f} in")
                q.setData(Qt.ItemDataRole.UserRole, i)
                self.list.addItem(q)
        self.describe_plan()
        self.timer.start()

    def _canvas_edited(self):
        self.canvas.set_sheet(*self.sheet())
        self.show_selection()
        self.timer.start()

    def _list_clicked(self, q):
        art = q.data(Qt.ItemDataRole.UserRole)
        for i in self.canvas.art_items():
            i.setSelected(i.art is art)

    def show_selection(self):
        sel = self.canvas.chosen()
        one = sel[0] if len(sel) == 1 else None
        self.sel.setVisible(one is not None)
        self.sel_note.setVisible(one is None)
        self.sel_note.setText(f"{len(sel)} pieces selected." if sel else
                              "Select artwork on the film to edit it.")
        if one:
            for k, sp in self.geo.items():
                sp.blockSignals(True)
                sp.setValue(getattr(one, k))
                sp.blockSignals(False)
            dpi = one.effective_dpi()
            self.dpi_note.setObjectName("warn" if dpi < 200 else "muted")
            self.dpi_note.setText(f"{dpi:.0f} dpi at this size" + (
                ". It may look soft; 300 dpi is ideal." if dpi < 200 else ""))
            self.dpi_note.style().polish(self.dpi_note)
        self.dpi_note.setVisible(one is not None)

    def set_geometry(self, k, v):
        sel = self.canvas.chosen()
        if len(sel) != 1:
            return
        self.snapshot()
        a, ratio = sel[0], sel[0].h / sel[0].w
        setattr(a, k, v)
        if k == "w":
            a.h = v * ratio
        elif k == "h":
            a.w = v / ratio
        self.items_changed(chosen=sel)

    def import_art(self, paths=None):
        if not paths:
            paths, _ = QFileDialog.getOpenFileNames(self, "Import artwork", "", IMAGES)
        if not paths:
            return
        self.snapshot()
        new, bad = [], []
        for path in paths:
            try:
                new.append(LayoutItem(path))
            except Exception:
                bad.append(os.path.basename(path))
        width = self.sheet()[0] - 0.5
        for a in new:
            if a.w > width:
                a.h *= width / a.w
                a.w = width
            a.y = max([i.y + i.h for i in self.items], default=0) + 0.25
            self.items.append(a)
        self.items_changed(chosen=new)
        if bad:
            self.error("Some files couldn't be opened", ", ".join(bad))

    def _each(self, fn):
        sel = self.canvas.chosen()
        if not sel:
            return self.say("Select artwork first")
        self.snapshot()
        for a in sel:
            fn(a)
        self.items_changed(chosen=sel)

    def rotate(self):
        self._each(lambda a: a.rotate_cw())

    def flip(self):
        self._each(lambda a: setattr(a, "flip_h", not a.flip_h))

    def center(self):
        w = self.sheet()[0]
        self._each(lambda a: setattr(a, "x", (w - a.w) / 2))

    def delete(self):
        sel = self.canvas.chosen()
        if sel:
            self.snapshot()
            self.items = [i for i in self.items if not any(i is a for a in sel)]
            self.items_changed()

    def duplicate(self):
        sel = self.canvas.chosen()
        if sel:
            self.snapshot()
            new = [a.clone() for a in sel]
            self.items += new
            self.items_changed(chosen=new)

    def add_copies(self):
        sel = self.canvas.chosen() or self.items[:1]
        if not sel:
            return self.say("Import artwork first")
        self.snapshot()
        for a in sel:
            self.items += [a.clone() for _ in range(int(self.copies.value()))]
        auto_arrange(self.items, self.sheet()[0])
        self.items_changed()

    def fill_sheet(self):
        sel = self.canvas.chosen() or self.items[:1]
        if not sel:
            return self.say("Import artwork first")
        if self.s.media_size()[1] is None:
            return self.say("Roll film has no fixed length. Use Add copies instead.")
        self.snapshot()
        w, h = self.sheet()
        for _ in range(500):
            extra = sel[0].clone()
            before = [(i, i.x, i.y, i.w, i.h, i.rotation) for i in self.items]
            self.items.append(extra)
            if auto_arrange(self.items, w) > h + 1e-6:
                self.items.pop()
                for i, *old in before:
                    i.x, i.y, i.w, i.h, i.rotation = old
                break
        self.items_changed()

    def arrange(self):
        if self.items:
            self.snapshot()
            auto_arrange(self.items, self.sheet()[0])
            self.items_changed()

    def select_all(self):
        for i in self.canvas.art_items():
            i.setSelected(True)

    def set_view(self, v):
        self.canvas.view = v
        self.views.set_value(v)
        self.refresh_preview()

    def refresh_preview(self):
        self.canvas.viewport().update()
        if not self.items:
            self.canvas.set_preview(None)
            self.facts.setText("%.1f × %.1f in film" % self.sheet())
            self.ml, self.est_s = {"color": 0, "white": 0, "channels": {}}, 0.0
            return
        w, h = self.sheet()
        try:
            views, ml = engine.preview(self.items, self.s, w, h, max(24, min(75, 1500 / h)))
        except Exception as ex:
            self.canvas.set_preview(None)
            return self.say(f"Preview failed: {ex}")
        self.canvas.set_preview(views.get(self.canvas.view))
        self.est_s = self.estimate()
        self.facts.setText(f"{w:.1f} × {h:.1f} in film     Color {ml['color']:.1f} ml     "
                           f"White {ml['white']:.1f} ml     Print time {about(self.est_s)}"
                           "  (estimated)")
        self.ml = ml

    def estimate(self):
        """Estimated seconds to print the current layout, 0 if it can't be planned."""
        if not self.items:
            return 0.0
        top = max(0.0, min(i.y for i in self.items))
        bottom = min(self.sheet()[1], max(i.y + i.h for i in self.items))
        left = min(i.x for i in self.items)
        right = max(i.x + i.w for i in self.items)
        try:
            return engine.estimate_seconds(self.s, bottom - top, right - left, self.time_factor)
        except ValueError:
            return 0.0

    # ------------------------------------------------------------- layouts

    def new_layout(self):
        if self.items and not self.ask("Start a new layout?", "Artwork on the film is cleared.",
                                       "New layout"):
            return
        self.snapshot()
        self.items, self.layout_path = [], None
        self.items_changed()

    def open_layout(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open layout", "", "Layout (*.dtflayout)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            items = [LayoutItem.from_dict(i) for i in d["items"]]
            settings = dict(d["settings"])
        except Exception as ex:
            return self.error("Couldn't open this layout", ex)
        self.snapshot()
        self.items, self.layout_path = items, path
        self.s.update(settings)
        self.sync_controls()
        self.items_changed()

    def save_layout(self):
        path = self.layout_path
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Save layout", "", "Layout (*.dtflayout)")
        if path and self._write_json(path, {"items": [i.to_dict() for i in self.items],
                                            "settings": self.s.to_dict()}, "Layout saved"):
            self.layout_path = path

    # ------------------------------------------------------------- printer

    def refresh_queues(self):
        names = spool.list_printers()
        if self.queue_name not in names:
            self.queue_name = next((n for n in names if "epson" in n.lower()), "")
        opts = [(n, n) for n in names]
        for c in (self.queue, self.queue_top):
            c.set_options(opts)
            c.set_value(self.queue_name)
            c.setPlaceholderText("Choose a printer")
        self.refresh_status()

    def choose_queue(self, name):
        self.queue_name = name
        self.queue.set_value(name)
        self.queue_top.set_value(name)
        self.refresh_status()

    def refresh_status(self):
        if not self.queue_name:
            text, info = "No printer", "No Epson printer found. Choose one above."
        else:
            text, driver, port = spool.status(self.queue_name)
            info = f"{text} on {port}. Driver: {driver}" if port else text
        self.status.setText(text)
        self.dot.setStyleSheet(f"color: {GOOD if text in spool.GOOD else BAD}; font-size: 11px;")
        self.conn.setText(info)
        row = self.jobs.currentRow()
        self.jobs.clear()
        found = spool.jobs(self.queue_name) if self.queue_name else []
        self._track_print(found)
        for j in found:
            q = QListWidgetItem(f"{j['name']}\n{j['status']}")
            q.setData(Qt.ItemDataRole.UserRole, j["id"])
            self.jobs.addItem(q)
        if self.jobs.count():
            self.jobs.setCurrentRow(max(0, min(row, self.jobs.count() - 1)))
        else:
            q = QListWidgetItem("No jobs waiting")
            q.setFlags(Qt.ItemFlag.NoItemFlags)
            self.jobs.addItem(q)

    def job_command(self, what):
        q = self.jobs.currentItem()
        jid = q.data(Qt.ItemDataRole.UserRole) if q else None
        if jid is None:
            return self.say("No job selected")
        try:
            spool.job_command(self.queue_name, jid, what)
        except Exception as ex:
            self.error(f"Couldn't {what} the job", ex)
        self.refresh_status()

    def need_printer(self):
        if self.queue_name:
            return True
        self.error("Choose a printer first", "Use the printer list beside the Print button.")
        return False

    def driver(self, which):
        if self.need_printer():
            spool.driver_dialog(self.queue_name, which)

    def _send(self, data, what):
        try:
            spool.send_bytes(self.queue_name, data, f"{NAME}: {what}")
        except Exception as ex:
            self.error(f"{what} couldn't be sent", ex)
            return False
        self.log(f"{what} sent")
        self.refresh_status()
        return True

    def nozzle_check(self):
        if self.need_printer():
            self._send(spool.nozzle_check(), "Nozzle check")

    def clean(self):
        if self.need_printer() and self.ask(
                "Clean the print head?", "This uses ink from every channel, including white. Don't "
                "switch the printer off until it finishes.", "Clean head"):
            if self._send(spool.head_clean(), "Head cleaning"):
                self.use_ink({c: CLEAN_ML for c, *_ in TANKS})

    def feed_film(self):
        if self.need_printer():
            self._send(engine.feed_job(self.feed.value()), "Film feed")

    # ---------------------------------------------------------------- jobs

    def busy(self):
        if self.worker and self.worker.is_alive():
            self.say("A job is already running")
            return True
        return False

    def _run(self, title, make, printer, keep=None, est=0.0):
        """make(path, progress, cancel) writes a job; then send or keep it.

        est is the expected print time in seconds, used for the countdown."""
        self.cancelled = False
        self.rip_t0 = time.time()
        self.b_print.setEnabled(False)
        self.b_file.setEnabled(False)
        self.bar.show()
        self.b_cancel.show()
        self.say("Preparing…")
        last = [0.0]

        def progress(f, text):
            if time.time() - last[0] > 0.08 or f >= 1:
                last[0] = time.time()
                self.bus.progress.emit(f, text)

        def work():
            t = time.time()
            path = keep
            try:
                if not keep:
                    fd, path = tempfile.mkstemp(suffix=".prn", prefix="dtfstudio_")
                    os.close(fd)
                st = make(path, progress, lambda: self.cancelled)
                if printer:
                    self.bus.progress.emit(1.0, "Sending to printer…")
                    spool.send_raw(printer, path, f"{NAME}: {title}")
                    self.bus.sent.emit({"doc": f"{NAME}: {title}", "title": title, "est": est,
                                        "ink": (st.get("ml") or {}).get("channels", {})})
                ink = st.get("ml")
                text = f"{title}: {'sent to ' + printer if printer else 'saved'} " \
                       f"in {time.time() - t:.0f} s, {st['bytes'] / 1e6:.1f} MB"
                if ink:
                    text += f", color {ink['color']:.2f} ml, white {ink['white']:.2f} ml"
                self.bus.done.emit(text)
            except engine.Cancelled:
                if keep:
                    engine.remove_quietly(keep)
                self.bus.done.emit(f"{title}: cancelled, nothing was sent")
            except Exception as ex:
                if keep:
                    engine.remove_quietly(keep)
                self.bus.failed.emit(str(ex) or type(ex).__name__)
            finally:
                if not keep and path:
                    engine.remove_quietly(path)
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _ready(self):
        if self.busy():
            return False
        if not self.items:
            self.error("Nothing to print yet", "Import artwork first.")
            return False
        try:
            engine.plan_summary(self.s, 1)
        except ValueError as ex:
            self.error("These settings can't be printed", ex)
            return False
        return True

    def _rip(self, title, printer, keep=None):
        items, s = [copy.copy(i) for i in self.items], copy.copy(self.s)
        w, h = self.sheet()
        self._run(title, lambda path, pr, ca: engine.rip(items, s, w, h, path, pr, ca),
                  printer, keep, self.estimate())

    def print_job(self):
        if not self._ready() or not self.need_printer():
            return
        self.refresh_preview()
        w, h = self.sheet()
        d = QDialog(self)
        d.setWindowTitle("Print")
        d.setMinimumWidth(430)
        v = QVBoxLayout(d)
        v.setContentsMargins(24, 22, 24, 20)
        v.setSpacing(10)
        v.addWidget(label(f"Print on {self.queue_name}?", "panelTitle", True))
        g = QGridLayout()
        g.setVerticalSpacing(8)
        modes = {"color_white": "Color and white", "color": "Color only", "white": "White only"}
        ml = getattr(self, "ml", {"color": 0, "white": 0})
        rows = [("Status", self.status.text()), ("Film", f"{w:.1f} × {h:.1f} in"),
                ("Layers", modes[self.s.print_mode]),
                ("Quality", self.s.resolution.replace("x", " × ") + " dpi"),
                ("Ink, estimated", f"{ml['color']:.1f} ml color, {ml['white']:.1f} ml white"),
                ("Print time", f"{about(self.estimate())}, estimated")]
        for i, (a, b) in enumerate(rows):
            g.addWidget(label(a, "muted"), i, 0)
            g.addWidget(label(b), i, 1)
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        out = [i for i in self.items if i.x < -1e-3 or i.y < -1e-3 or i.x + i.w > w + 1e-3
               or i.y + i.h > h + 1e-3]
        if out:
            v.addWidget(label("Artwork outlined in red extends past the film and will be "
                              "cropped.", "warn", True))
        short = [tank_name(ch, name, self.s.slots) for ch, name, _ in TANKS
                 if ml.get("channels", {}).get(ch, 0) > 0.001 and
                 (self.ink_left(ch) < ml["channels"][ch] or
                  self.ink_left(ch) < LOW * self.ink["tank_ml"])]
        if short:
            v.addWidget(label("Ink may be low: " + ", ".join(short) +
                              ". Check the tanks before printing.", "warn", True))
        v.addSpacing(6)
        b = QHBoxLayout()
        b.addStretch(1)
        b.addWidget(button("Cancel", d.reject))
        ok = button("Print", d.accept, "printer", "primary")
        ok.setDefault(True)
        b.addWidget(ok)
        v.addLayout(b)
        if d.exec():
            self._rip("Print job", self.queue_name)

    def rip_to_file(self):
        if not self._ready():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save RIP file", "", "RIP file (*.prn)")
        if path:
            self._rip(os.path.basename(path), None, path)

    def print_chart(self, kind):
        if self.busy() or not self.need_printer():
            return
        chosen = [c for c, b in self.ch.items() if b.isChecked()]
        if not chosen:
            return self.say("Choose at least one channel")
        s = copy.copy(self.s)
        name = "Solid bars" if kind == "purge" else "Ink steps"
        self._run(name, lambda path, pr, ca: engine.chart(kind, s, chosen, path, pr, ca),
                  self.queue_name)

    def send_file(self):
        if self.busy() or not self.need_printer():
            return
        src, _ = QFileDialog.getOpenFileName(self, "Send saved RIP file", "", "RIP file (*.prn)")
        if not src or not self.ask("Send this file to the printer?",
                                   f"{os.path.basename(src)} starts printing on "
                                   f"{self.queue_name}.", "Send"):
            return
        printer = self.queue_name

        def make(_, progress, cancel):
            spool.send_raw(printer, src, f"{NAME}: {os.path.basename(src)}", progress=progress)
            return {"bytes": os.path.getsize(src)}
        self._run(os.path.basename(src), make, None, None)

    def cancel(self):
        self.cancelled = True
        self.say("Cancelling…")

    def _on_progress(self, f, text):
        self.bar.setValue(int(f * 1000))
        spent = time.time() - self.rip_t0
        if 0.03 < f < 1 and spent > 2:
            text += f"  ·  {fmt_time(spent * (1 - f) / f)} left to prepare"
        self.msg.setText(text)

    # ----------------------------------------------------- ink and timing

    def ink_left(self, ch):
        return max(0.0, self.ink["tank_ml"] - self.ink["used"].get(ch, 0.0))

    def use_ink(self, per_channel):
        for ch, v in per_channel.items():
            self.ink["used"][ch] = self.ink["used"].get(ch, 0.0) + float(v)
        self.show_ink()
        self.save_config()

    def refill(self, channels):
        for ch in channels:
            self.ink["used"][ch] = 0.0
        self.show_ink()
        self.save_config()
        names = [tank_name(c, n, self.s.slots) for c, n, _ in TANKS if c in channels]
        self.say("All tanks marked full" if len(channels) == len(TANKS)
                 else f"{names[0]} tank marked full")

    def set_tank(self, v):
        self.ink["tank_ml"] = float(v)
        self.show_ink()
        self.save_config()

    def show_ink(self):
        full = self.ink["tank_ml"]
        whites = set(self.s.slots)
        levels = {}
        for ch, name, _ in TANKS:
            left = self.ink_left(ch)
            f = left / full if full else 0.0
            levels[ch] = f
            n, bar, amount, color = self.tank_rows[ch]
            n.setText(tank_name(ch, name, whites))
            fill = WHITE_INK if ch in whites else color
            edge = WHITE_EDGE if ch in whites else "#d3e5f8"
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {edge}; border-radius: 4px; max-height: 8px; }}"
                f"QProgressBar::chunk {{ background: {fill}; border-radius: 3px; }}")
            bar.setValue(int(f * 1000))
            amount.setText(f"{f * 100:.0f} %  ·  {left:.1f} ml")
            amount.setObjectName("warn" if f < LOW else "muted")
            amount.style().polish(amount)
        self.gauge.set_levels(levels, whites)

    def open_ink(self):
        i = 5
        self.rail.button(i).setChecked(True)
        self.stack.setCurrentIndex(i)

    def _on_sent(self, info):
        if info["ink"]:
            self.use_ink(info["ink"])
        if info["est"] > 0:
            self.printing = dict(info, t0=time.time(), started=None, seen=False)
            self.tick.start()
            self._tick()

    def _tick(self):
        pr = self.printing
        if not pr:
            self.tick.stop()
            self.eta.hide()
            return
        t0 = pr["started"] or pr["t0"]
        left = pr["est"] - (time.time() - t0)
        if left > 0:
            self.eta.setText(f"Printing  ·  {fmt_time(left)} left")
        elif time.time() - t0 < pr["est"] * 2.5 + 60:
            self.eta.setText("Printing  ·  finishing up")
        else:
            self.printing = None
            return self._tick()
        self.eta.show()

    def _track_print(self, found):
        """Called with the queue's jobs; works out when the tracked print ends."""
        pr = self.printing
        if not pr:
            return
        mine = [j for j in found if j["name"] == pr["doc"]]
        if mine:
            pr["seen"] = True
            if pr["started"] is None and mine[0]["status"] == "Printing":
                pr["started"] = time.time()
            return
        if not pr["seen"] and time.time() - pr["t0"] < 20:
            return
        took = time.time() - (pr["started"] or pr["t0"])
        if pr["seen"] and pr["est"] > 30 and took > 10:
            # Learn from real prints so later estimates fit this printer.
            ratio = min(3.0, max(0.33, took / pr["est"]))
            self.time_factor = min(3.0, max(0.33, self.time_factor * (0.7 + 0.3 * ratio)))
            self.save_config()
        self.printing = None
        self._tick()
        if pr["seen"]:
            self.log(f"{pr['title']}: finished printing in {fmt_time(took)}")
        self.refresh_preview()

    def _finish(self):
        self.bar.hide()
        self.b_cancel.hide()
        self.b_print.setEnabled(True)
        self.b_file.setEnabled(True)
        self.refresh_status()

    def _on_done(self, text):
        self._finish()
        self.log(text)

    def _on_failed(self, text):
        self._finish()
        self.log(f"Failed: {text}")
        self.error("The job failed", text)

    # ---------------------------------------------------------------- misc

    def say(self, text):
        self.msg.setText(text)

    def log(self, text):
        self.say(text)
        self.history.insertItem(0, time.strftime("%H:%M  ") + text)

    def _box(self, title, text):
        b = QMessageBox(self)
        b.setWindowTitle(NAME)
        b.setText(f"<b>{title}</b>")
        b.setInformativeText(str(text))
        return b

    def error(self, title, text):
        self._box(title, text).exec()

    def ask(self, title, text, yes):
        b = self._box(title, text)
        ok = b.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        b.addButton(QMessageBox.StandardButton.Cancel)
        b.exec()
        return b.clickedButton() is ok

    def help(self):
        self._box("Getting started", (
            "1. Choose your Epson beside the Print button.\n"
            "2. On Care, run a nozzle check, then print solid bars to see which channels hold "
            "white.\n"
            "3. Set that on Printer, under “White ink is in”.\n"
            "4. Import a PNG with a transparent background and place it on the film.\n"
            "5. Pick a preset from the Presets menu and check the White layer view.\n"
            "6. Print a 2 × 2 in test before a full sheet.")).exec()

    def _load_config(self):
        try:
            with open(CONFIG, encoding="utf-8") as f:
                d = json.load(f)
            self.s.update(d["settings"])
            self.queue_name = str(d["queue"])
            ink = d.get("ink", {})
            self.ink["tank_ml"] = float(ink.get("tank_ml", 20.0))
            self.ink["used"] = {str(k): float(v) for k, v in ink.get("used", {}).items()}
            self.time_factor = min(3.0, max(0.33, float(d.get("time_factor", 1.0))))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        if self.s.icc_profile and not os.path.exists(self.s.icc_profile):
            self.s.icc_profile = ""

    def closeEvent(self, e):
        if self.worker and self.worker.is_alive() and not self.ask(
                "Quit while a job is running?", "The current job may be incomplete.", "Quit"):
            return e.ignore()
        self.save_config()
        e.accept()

    def save_config(self):
        try:
            with open(CONFIG, "w", encoding="utf-8") as f:
                json.dump({"settings": self.s.to_dict(), "queue": self.queue_name,
                           "ink": self.ink, "time_factor": self.time_factor}, f, indent=2)
        except OSError:
            pass


def dark_title_bar(win):
    try:
        import ctypes
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(win.winId()), 20, ctypes.byref(on), 4)
    except Exception:
        pass


def make_app():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(NAME)
    app.setStyleSheet(QSS)
    return app


def main():
    app = make_app()
    w = Window()
    dark_title_bar(w)
    w.show()
    files = [p for p in sys.argv[1:] if os.path.isfile(p)]
    if files:
        w.import_art(files)
    sys.exit(app.exec())
