"""Icons drawn in the current text colour, so they are sharp at any size and follow dark and light mode."""
from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QFont, QIcon, QIconEngine, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygonF
from PyQt5.QtWidgets import QApplication

SIZE = 20  # icons are drawn in a square of this size


def line(painter, *points):
    painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))


def solid(painter, *points):
    painter.setBrush(painter.pen().color())
    painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
    painter.setBrush(Qt.NoBrush)


def select(p):
    solid(p, (5, 2), (5, 16), (8.6, 12.8), (11, 17.8), (13, 16.9), (10.7, 12), (15.4, 11.7))


def hand(p):
    p.setPen(QPen(p.pen().color(), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for x, top in ((6.8, 5), (9.4, 3.4), (12, 3.8), (14.6, 5.8)):
        line(p, (x, top), (x, 12))
    solid(p, (3.4, 10.2), (6.8, 12.5), (6.8, 11), (14.6, 11), (14.2, 14.5), (12.6, 17), (8.2, 17))


def zoom(p):
    p.drawEllipse(QPointF(8.5, 8.5), 5.5, 5.5)
    line(p, (12.6, 12.6), (17.5, 17.5))
    line(p, (6, 8.5), (11, 8.5))
    line(p, (8.5, 6), (8.5, 11))


def wire(p):
    line(p, (3, 15), (10, 15), (10, 5), (17, 5))
    p.setBrush(p.pen().color())
    for x, y in ((3, 15), (17, 5)):
        p.drawEllipse(QPointF(x, y), 1.4, 1.4)


def text(p):
    line(p, (4, 6), (4, 4), (16, 4), (16, 6))
    line(p, (10, 4), (10, 16))
    line(p, (7.8, 16), (12.2, 16))


def undo(p):
    path = QPainterPath(QPointF(4, 7.5))
    path.lineTo(12, 7.5)
    path.arcTo(QRectF(8.2, 7.5, 8, 8), 90, -180)
    path.lineTo(8, 15.5)
    p.drawPath(path)
    line(p, (7.5, 4), (4, 7.5), (7.5, 11))


def redo(p):
    p.translate(SIZE, 0)
    p.scale(-1, 1)
    undo(p)


def rotate(p):
    p.drawArc(QRectF(3.5, 4, 12, 12), 45 * 16, 290 * 16)
    solid(p, (17.6, 3.6), (17, 8.6), (12.6, 6.6))


def duplicate(p):
    p.drawRect(QRectF(7, 7, 10, 10))
    line(p, (13, 4), (13, 3), (3, 3), (3, 13), (4, 13))


def delete(p):
    line(p, (3.5, 5.5), (16.5, 5.5))
    line(p, (8, 5), (8, 3), (12, 3), (12, 5))
    line(p, (5, 5.5), (6, 17), (14, 17), (15, 5.5))
    line(p, (8.5, 8.5), (8.5, 14))
    line(p, (11.5, 8.5), (11.5, 14))


def terminal(name, is_input):
    """Icon of a circuit input or output"""
    def draw(p):
        font = QFont("Arial")
        font.setPixelSize(11)
        p.setFont(font)
        p.drawText(QRectF(0 if is_input else 10, 0, 10, SIZE), Qt.AlignCenter, name)
        line(p, (10, 10), (19, 10)) if is_input else line(p, (1, 10), (10, 10))
    return draw


def part(make_item, reach):
    """Icon of a gate or circuit part: the part itself, as drawn on the canvas up to `reach` from its centre."""
    def draw(p):
        item = make_item()
        area = (item.childrenBoundingRect() | item.body_rect()) & QRectF(-reach, -reach, 2 * reach, 2 * reach)
        p.setClipRect(QRectF(0, 0, SIZE, SIZE))
        scale = SIZE / max(area.width(), area.height())
        p.translate(SIZE / 2, SIZE / 2)
        p.scale(scale, scale)
        p.translate(-area.center())
        item.pen_width, item.symbol_size = 1.3 / scale, 24
        item.paint(p, None, None)
    return draw


def block(caption):
    """Icon of a flip-flop, multiplexer...: their real labels would be too small to read."""
    def draw(p):
        p.drawRect(QRectF(2, 1, 16, 18))
        for y in (6, 14):
            line(p, (0, y), (2, y))
            line(p, (18, y), (20, y))
        lines = caption.split("\n")
        font = QFont("Arial")
        font.setPixelSize(9 if max(map(len, lines)) < 3 else 7)
        p.setFont(font)
        for n, words in enumerate(lines):
            p.drawText(QRectF(0, 1 + 18 * n / len(lines), SIZE, 18 / len(lines)), Qt.AlignCenter, words)
    return draw


class Engine(QIconEngine):
    def __init__(self, draw):
        super().__init__()
        self.draw = draw

    def clone(self):
        return Engine(self.draw)

    def paint(self, painter, rect, mode, state):
        group = QPalette.Disabled if mode == QIcon.Disabled else QPalette.Active
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(rect.topLeft())
        painter.scale(rect.width() / SIZE, rect.height() / SIZE)
        painter.setPen(QPen(QApplication.palette().color(group, QPalette.ButtonText), 1.4,
                            Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        self.draw(painter)
        painter.restore()

    def pixmap(self, size, mode, state):
        pixmap = QPixmap(size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, pixmap.rect(), mode, state)
        painter.end()
        return pixmap


def icon(draw):
    return QIcon(Engine(draw))
