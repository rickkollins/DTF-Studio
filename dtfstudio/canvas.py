"""Film canvas: place, drag and resize artwork, with rulers and print previews."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView

from .widgets import ACCENT, BAD, BG, LINE, MUTED, SURFACE

PX = 100.0      # scene units per inch
RULER = 24


def to_pixmap(im, limit=1600):
    im = im.copy()
    im.thumbnail((limit, limit))
    im = im.convert("RGBA")
    q = QImage(im.tobytes(), im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(q.copy())


class ArtItem(QGraphicsItem):
    def __init__(self, art, canvas):
        super().__init__()
        self.art, self.canvas = art, canvas
        self.resizing = False
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable
                      | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                      | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.reload()

    def reload(self):
        self.pix = to_pixmap(self.art.transformed())
        self.sync()

    def sync(self):
        self.prepareGeometryChange()
        self.canvas.syncing = True
        self.setPos(self.art.x * PX, self.art.y * PX)
        self.canvas.syncing = False
        self.update()

    def rect(self):
        return QRectF(0, 0, self.art.w * PX, self.art.h * PX)

    def grip(self):
        n = 14 / max(self.canvas.zoom(), 1e-3)
        r = self.rect()
        return QRectF(r.right() - n / 2, r.bottom() - n / 2, n, n)

    def boundingRect(self):
        n = 12 / max(self.canvas.zoom(), 1e-3)
        return self.rect().adjusted(-n, -n, n, n)

    def paint(self, p, *_):
        if self.canvas.view == "art":
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(self.rect(), self.pix, QRectF(self.pix.rect()))
        w, h = self.canvas.sheet
        a = self.art
        out = a.x < -1e-3 or a.y < -1e-3 or a.x + a.w > w + 1e-3 or a.y + a.h > h + 1e-3
        if self.isSelected() or out:
            pen = QPen(QColor(BAD if out else ACCENT), 2)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.rect())
        if self.isSelected():
            p.setBrush(QColor(ACCENT))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(self.grip())

    def hoverMoveEvent(self, e):
        on = self.isSelected() and self.grip().contains(e.pos())
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if on else Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.canvas.edit_started.emit()
            if self.isSelected() and self.grip().contains(e.pos()):
                self.resizing = True
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if not self.resizing:
            return super().mouseMoveEvent(e)
        self.prepareGeometryChange()
        ratio = self.art.h / self.art.w
        self.art.w = max(0.2, e.pos().x() / PX, e.pos().y() / PX / ratio)
        self.art.h = self.art.w * ratio
        self.canvas.edited.emit()

    def mouseReleaseEvent(self, e):
        self.resizing = False
        super().mouseReleaseEvent(e)
        self.canvas.edited.emit()

    def itemChange(self, change, value):
        if (change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged
                and not self.canvas.syncing):
            self.art.x, self.art.y = self.pos().x() / PX, self.pos().y() / PX
            self.canvas.edited.emit()
        return super().itemChange(change, value)


class Canvas(QGraphicsView):
    edit_started = Signal()
    edited = Signal()
    selected = Signal()
    dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.sheet, self.view, self.syncing = (13.0, 19.0), "art", False
        self.preview = None
        self.fitted = True
        self.setScene(QGraphicsScene(self))
        self.scene().selectionChanged.connect(self.selected)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setAcceptDrops(True)
        self.setAccessibleName("Film canvas")

    def zoom(self):
        return self.transform().m11()

    def set_sheet(self, w, h):
        if (w, h) != self.sheet:
            self.sheet = (w, h)
            if self.fitted:
                self.fit()
        m = 60
        self.scene().setSceneRect(-m, -m, w * PX + 2 * m, h * PX + 2 * m)
        self.viewport().update()

    def set_items(self, arts, chosen=()):
        self.scene().blockSignals(True)
        self.scene().clear()
        for a in arts:
            it = ArtItem(a, self)
            self.scene().addItem(it)
            it.setSelected(a in chosen)
        self.scene().blockSignals(False)
        self.selected.emit()

    def art_items(self):
        return [i for i in self.scene().items(Qt.SortOrder.AscendingOrder)
                if isinstance(i, ArtItem)]

    def chosen(self):
        return [i.art for i in self.art_items() if i.isSelected()]

    def fit(self):
        w, h = self.sheet
        self.scene().setSceneRect(-60, -60, w * PX + 120, h * PX + 120)
        self.fitInView(QRectF(-45, -45, w * PX + 90, h * PX + 90),
                       Qt.AspectRatioMode.KeepAspectRatio)
        self.fitted = True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fitted:
            self.fit()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            f = 1.0015 ** e.angleDelta().y()
            if 0.05 < self.zoom() * f < 20:
                self.scale(f, f)
                self.fitted = False
        else:
            super().wheelEvent(e)

    def set_preview(self, arr):
        if arr is None:
            self.preview = None
        else:
            h, w, _ = arr.shape
            q = QImage(arr.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
            self.preview = QPixmap.fromImage(q.copy())
        self.viewport().update()

    def drawBackground(self, p, rect):
        p.fillRect(rect, QColor(BG))
        page = QRectF(0, 0, self.sheet[0] * PX, self.sheet[1] * PX)
        if self.view != "art" and self.preview:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(page, self.preview, QRectF(self.preview.rect()))
            edge = QPen(QColor("#555b62"), 1)
            edge.setCosmetic(True)
            p.setPen(edge)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(page)
        else:
            p.fillRect(page, QColor("#d4d7d9"))
            grid = QPen(QColor("#bcc1c4"), 1)
            grid.setCosmetic(True)
            p.setPen(grid)
            for i in range(1, int(self.sheet[0]) + 1):
                p.drawLine(QPointF(i * PX, 0), QPointF(i * PX, page.bottom()))
            for i in range(1, int(self.sheet[1]) + 1):
                p.drawLine(QPointF(0, i * PX), QPointF(page.right(), i * PX))

    def drawForeground(self, p, _):
        """Rulers stay fixed to the viewport edges."""
        p.save()
        p.resetTransform()
        vw, vh = self.viewport().width(), self.viewport().height()
        p.fillRect(0, 0, vw, RULER, QColor(SURFACE))
        p.fillRect(0, 0, RULER, vh, QColor(SURFACE))
        f = p.font()
        f.setPixelSize(10)
        p.setFont(f)
        px = PX * self.zoom()
        every = next((n for n in (1, 2, 5, 10, 20, 50) if n * px >= 34), 100)
        o = self.mapFromScene(QPointF(0, 0))
        for horizontal, length, size in ((True, self.sheet[0], vw), (False, self.sheet[1], vh)):
            start = o.x() if horizontal else o.y()
            for i in range(0, int(length) + 1):
                at = int(start + i * px)
                if not RULER <= at <= size:
                    continue
                big = i % every == 0
                p.setPen(QColor(MUTED if big else LINE))
                if horizontal:
                    p.drawLine(at, RULER - (9 if big else 5), at, RULER)
                    if big:
                        p.drawText(at + 3, 13, str(i))
                else:
                    p.drawLine(RULER - (9 if big else 5), at, RULER, at)
                    if big:
                        p.drawText(3, at + 12, str(i))
        p.fillRect(0, 0, RULER, RULER, QColor(SURFACE))
        if not self.art_items():
            p.setPen(QColor("#4d5358"))
            f.setPixelSize(15)
            p.setFont(f)
            c = self.mapFromScene(QPointF(self.sheet[0] * PX / 2, self.sheet[1] * PX / 2))
            p.drawText(QRectF(c.x() - 170, c.y() - 30, 340, 60), Qt.AlignmentFlag.AlignCenter,
                       "Drop PNG artwork here\nor press Ctrl+I to import")
        p.restore()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, e):
        self.dropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()
