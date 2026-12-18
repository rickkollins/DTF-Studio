"""Theme and small controls shared by every panel."""

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QDoubleSpinBox, QFrame,
                               QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QVBoxLayout,
                               QWidget)

# Light sky-blue theme, matching the ESP32 relay timer's web page.
BG, SURFACE, RAISED, LINE = "#eaf6ff", "#f7fbff", "#ffffff", "#d3e5f8"
TEXT, MUTED, FAINT = "#0d2a47", "#4a6a8a", "#8aa5c0"
ACCENT, ACCENT_LIGHT, ACCENT_DEEP, SOFT = "#2f8cff", "#5fc3ff", "#3d6dff", "#e1f0ff"
GOOD, BAD, WARN = "#0f9e7a", "#e8455b", "#d9771f"
ON_ACCENT = "#ffffff"
GRADIENT = (f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ACCENT_LIGHT}, "
            f"stop:0.55 {ACCENT}, stop:1 {ACCENT_DEEP})")
INK = {"C": "#19b5e5", "M": "#ea3d92", "Y": "#f2c200", "K": "#3a4a5c"}
# Tanks as the printer sees them.  LC and LM hold white ink after the DTF conversion.
TANKS = (("K", "Black", INK["K"]), ("C", "Cyan", INK["C"]), ("M", "Magenta", INK["M"]),
         ("Y", "Yellow", INK["Y"]), ("LC", "Light cyan", "#7fd6f2"),
         ("LM", "Light magenta", "#f3a3cb"))
WHITE_INK, WHITE_EDGE = "#dde6f0", "#b9cde3"   # white ink drawn visibly on a light theme
LOW = 0.15


def tank_name(ch, name, whites):
    """'White (LC slot)' for slots that hold white ink, else the channel name."""
    return f"White ({ch} slot)" if ch in whites else name

QSS = f"""
* {{ font-family: 'Segoe UI Variable Text','Segoe UI'; font-size: 13px; color: {TEXT}; }}
QMainWindow, QDialog, #root {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
  stop:0 {BG}, stop:1 #cfe8ff); }}
#header, #rail, #panel, #footer {{ background: {SURFACE}; }}
#header {{ border-bottom: 1px solid {LINE}; }}
#footer {{ border-top: 1px solid {LINE}; }}
#panel {{ border-right: 1px solid {LINE}; }}
#rail {{ border-right: 1px solid {LINE}; }}
#panelTitle {{ font-size: 20px; font-weight: 700; }}
#brand {{ font-size: 15px; font-weight: 700; color: {ACCENT}; }}
#section {{ font-size: 13px; font-weight: 600; padding-top: 10px; }}
#muted {{ color: {MUTED}; font-size: 12px; }}
#warn {{ color: {WARN}; font-size: 12px; }}
#rule {{ background: {LINE}; }}
QLabel {{ background: transparent; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}

QMenuBar {{ background: transparent; spacing: 2px; }}
QMenuBar::item {{ padding: 7px 12px; border-radius: 8px; background: transparent; }}
QMenuBar::item:selected, QMenuBar::item:pressed {{ background: {SOFT}; }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 8px 30px 8px 12px; border-radius: 8px; min-width: 170px; }}
QMenu::item:selected {{ background: {SOFT}; color: {TEXT}; }}
QMenu::item:disabled {{ color: {FAINT}; }}
QMenu::icon {{ padding-left: 10px; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 6px 8px; }}

QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 10px;
  padding: 7px 13px; }}
QPushButton:hover {{ background: {SOFT}; border-color: #b9d6f6; }}
QPushButton:pressed {{ background: #d2e7ff; }}
QPushButton:disabled {{ color: {FAINT}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton#primary {{ background: {GRADIENT}; border: none; color: {ON_ACCENT};
  font-weight: 600; padding: 9px 24px; border-radius: 12px; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
  stop:0 #7fd0ff, stop:0.55 #4a9bff, stop:1 #5582ff); }}
QPushButton#primary:pressed {{ background: {ACCENT_DEEP}; }}
QPushButton#primary:disabled {{ background: #b8d3f0; color: #f2f8ff; }}
QPushButton#rail {{ background: transparent; border: none; border-radius: 12px; padding: 0; }}
QPushButton#seg {{ background: transparent; border: none; border-radius: 9px; padding: 6px 8px;
  color: {MUTED}; font-weight: 600; }}
QPushButton#seg:hover {{ color: {TEXT}; }}
QPushButton#seg:checked {{ background: {GRADIENT}; color: {ON_ACCENT}; }}
QPushButton#tool {{ padding: 6px; }}
#segbox {{ background: {SOFT}; border-radius: 12px; }}

QComboBox, QDoubleSpinBox, QLineEdit {{ background: {RAISED}; border: 1px solid {LINE};
  border-radius: 10px; padding: 6px 9px; min-height: 18px;
  selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QComboBox:hover, QDoubleSpinBox:hover {{ border-color: #a9cbf2; }}
QComboBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE}; padding: 4px;
  outline: none; selection-background-color: {SOFT}; selection-color: {TEXT}; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; }}

QSlider::groove:horizontal {{ height: 4px; background: {SOFT}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -6px 0; border-radius: 8px;
  background: {RAISED}; border: 1px solid #a9cbf2; }}
QSlider::handle:horizontal:focus {{ background: {ACCENT}; border-color: {ACCENT}; }}

QListWidget {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 12px; padding: 4px;
  outline: none; }}
QListWidget::item {{ padding: 7px 8px; border-radius: 8px; }}
QListWidget::item:selected {{ background: {SOFT}; color: {TEXT}; }}
QCheckBox {{ spacing: 8px; padding: 3px 0; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid #a9cbf2;
  background: {RAISED}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox:focus {{ color: {ACCENT}; }}
QProgressBar {{ background: {SOFT}; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {GRADIENT}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle {{ background: #c3d9f1; border-radius: 4px; min-height: 30px; min-width: 30px;
  margin: 1px; }}
QScrollBar::handle:hover {{ background: #a9cbf2; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 5px; }}
"""

GLYPH = {
    "layout": 0xE8B9, "white": 0xE81E, "color": 0xE790, "printer": 0xE749, "head": 0xE9E9,
    "care": 0xE90F, "jobs": 0xE8FD, "open": 0xE8E5, "save": 0xE74E, "add": 0xE710,
    "copy": 0xE8C8, "delete": 0xE74D, "rotate": 0xE7AD, "flip": 0xE8AB, "arrange": 0xE80A,
    "undo": 0xE7A7, "redo": 0xE7A6, "fit": 0xE9A6, "refresh": 0xE72C, "settings": 0xE713,
    "pause": 0xE769, "play": 0xE768, "cancel": 0xE711, "file": 0xE8A5, "info": 0xE946,
    "center": 0xE8E3, "clean": 0xEA99, "check": 0xE73E,
}


def icon(name, color=TEXT, size=18):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    f = QFont()
    f.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
    f.setPixelSize(size - 2)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, chr(GLYPH[name]))
    p.end()
    return QIcon(pm)


def label(text, name=None, wrap=False):
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setIndent(0)
    l.setWordWrap(wrap)
    return l


def button(text, slot=None, ic=None, name=None, tip=None):
    b = QPushButton(text)
    if ic:
        b.setIcon(icon(ic, ON_ACCENT if name == "primary" else TEXT))
        b.setIconSize(QSize(18, 18))
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    if slot:
        b.clicked.connect(lambda *_: slot())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def rule():
    f = QFrame()
    f.setObjectName("rule")
    f.setFixedHeight(1)
    return f


class RailButton(QPushButton):
    def __init__(self, text, glyph):
        super().__init__()
        self.setObjectName("rail")
        self.text_, self.glyph = text, glyph
        self.setCheckable(True)
        self.setFixedSize(72, 60)
        self.setAccessibleName(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        if on or self.underMouse() or self.hasFocus():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(SOFT if on else "#eef6ff"))
            p.drawRoundedRect(self.rect().adjusted(4, 2, -4, -2), 9, 9)
        c = ACCENT if on else (TEXT if self.underMouse() else MUTED)
        icon(self.glyph, c, 22).paint(p, 25, 9, 22, 22)
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(TEXT if on else MUTED))
        p.drawText(QRectF(0, 34, 72, 18), Qt.AlignmentFlag.AlignCenter, self.text_)


class Combo(QComboBox):
    """Combo box over (value, label) pairs that ignores stray wheel scrolling."""
    picked = Signal(object)

    def __init__(self, options=()):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumContentsLength(8)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.set_options(options)
        self.activated.connect(lambda i: self.picked.emit(self.values[i]))

    def set_options(self, options):
        self.values = [o[0] for o in options]
        self.clear()
        self.addItems([str(o[1]) for o in options])

    def set_value(self, v):
        self.setCurrentIndex(self.values.index(v) if v in self.values else -1)

    def wheelEvent(self, e):
        e.ignore()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        f = QFont()
        f.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        f.setPixelSize(10)
        p.setFont(f)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(self.width() - 25, 0, 18, self.height()),
                   Qt.AlignmentFlag.AlignCenter, chr(0xE70D))


class Spin(QDoubleSpinBox):
    def __init__(self, lo, hi, decimals=0, suffix="", step=None):
        super().__init__()
        self.setRange(lo, hi)
        self.setDecimals(decimals)
        self.setSuffix(suffix)
        self.setSingleStep(step or 10 ** -decimals)
        self.setKeyboardTracking(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        e.ignore()


class Segmented(QFrame):
    picked = Signal(object)

    def __init__(self, options):
        super().__init__()
        self.setObjectName("segbox")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.values = [o[0] for o in options]
        for i, (_, text) in enumerate(options):
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b, i)
            lay.addWidget(b, 1)
        self.group.idClicked.connect(lambda i: self.picked.emit(self.values[i]))

    def set_value(self, v):
        if v in self.values:
            self.group.button(self.values.index(v)).setChecked(True)


class Switch(QAbstractButton):
    def __init__(self, name):
        super().__init__()
        self.setCheckable(True)
        self.setFixedSize(40, 22)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        p.setPen(QColor(ACCENT) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT if on else "#c3d9f1"))
        p.drawRoundedRect(QRectF(1, 1, 38, 20), 10, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(RAISED))
        p.drawEllipse(QRectF(21 if on else 4, 4, 14, 14))


class SliderRow(QWidget):
    changed = Signal(float)

    def __init__(self, text, lo, hi, decimals=0, suffix="", color=None):
        super().__init__()
        self.k = 10 ** decimals
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(3)
        top = QHBoxLayout()
        top.addWidget(label(text), 1)
        self.spin = Spin(lo, hi, decimals, suffix)
        self.spin.setFixedWidth(84)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.spin.setAccessibleName(text)
        top.addWidget(self.spin)
        lay.addLayout(top)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(round(lo * self.k), round(hi * self.k))
        self.slider.setAccessibleName(text)
        self.slider.wheelEvent = lambda e: e.ignore()
        if color:
            self.slider.setStyleSheet(
                f"QSlider::sub-page:horizontal {{ background: {color}; border-radius: 2px; }}")
        lay.addWidget(self.slider)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)

    def _from_slider(self, v):
        self.spin.setValue(v / self.k)

    def _from_spin(self, v):
        self.slider.blockSignals(True)
        self.slider.setValue(round(v * self.k))
        self.slider.blockSignals(False)
        self.changed.emit(v)

    def set_value(self, v):
        self.spin.blockSignals(True)
        self.spin.setValue(v)
        self.spin.blockSignals(False)
        self.slider.blockSignals(True)
        self.slider.setValue(round(v * self.k))
        self.slider.blockSignals(False)


class InkGauge(QAbstractButton):
    """Six small tank bars for the footer. Click to open the ink levels."""

    def __init__(self):
        super().__init__()
        self.levels, self.whites = {}, set()
        self.setFixedSize(6 * 9 + 5 * 4 + 2, 24)
        self.setAccessibleName("Ink levels")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_levels(self, levels, whites):
        self.levels, self.whites = dict(levels), set(whites)
        tip = ["Ink levels (estimated)"]
        for ch, name, _ in TANKS:
            f = self.levels.get(ch, 1.0)
            tip.append(f"{tank_name(ch, name, self.whites)}: {f * 100:.0f} %")
        self.setToolTip("\n".join(tip))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, (ch, _, color) in enumerate(TANKS):
            f = max(0.0, min(1.0, self.levels.get(ch, 1.0)))
            r = QRectF(1 + i * 13, 1, 9, 22)
            p.setPen(QColor(WARN if f < LOW else LINE))
            p.setBrush(QColor(SOFT))
            p.drawRoundedRect(r, 3, 3)
            if f > 0:
                fill = QRectF(r.x() + 1, r.bottom() - 1 - (r.height() - 2) * f, r.width() - 2,
                              (r.height() - 2) * f)
                p.setPen(QColor(WHITE_EDGE) if ch in self.whites else Qt.PenStyle.NoPen)
                p.setBrush(QColor(WHITE_INK if ch in self.whites else color))
                p.drawRoundedRect(fill, 2, 2)


def fmt_time(sec):
    """1:05, 12:30 or 1:02:03"""
    sec = max(0, int(round(sec)))
    h, rest = divmod(sec, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


def about(sec):
    """'about 4 min' style wording for estimates."""
    if sec < 60:
        return "under a minute"
    m = round(sec / 60)
    return f"about {m} min" if m < 60 else f"about {m // 60} h {m % 60:02d} min"
