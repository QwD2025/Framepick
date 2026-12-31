from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)


ASSETS = Path(__file__).resolve().parent / "assets"
ACCENT = "#ffbd9c"
FG = "#f4f3f5"
SECOND = "#aeb5c7"


@lru_cache(maxsize=160)
def icon(name, color=FG):
    svg = (ASSETS / "icons" / (name + ".svg")).read_text().replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    paint = QPainter(pix)
    renderer.render(paint)
    paint.end()
    return QIcon(pix)


@lru_cache(maxsize=4)
def star_icon(mark, active):
    color = "#ffd451" if active else "#ffffff"
    data = (ASSETS/"icons/star.svg").read_text().replace("currentColor",color)
    if active:
        data = data.replace('fill="none"',f'fill="{color}"')
    pix = QPixmap(64,64)
    pix.fill(Qt.transparent)
    paint = QPainter(pix)
    paint.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(data.encode())).render(paint, QRectF(1,1,55 if mark else 62,55 if mark else 62))
    if mark:
        paint.setBrush(QColor("#24252a"))
        paint.setPen(QPen(QColor(color),3.6))
        paint.drawEllipse(34,34,26,26)
        paint.drawLine(47,39,47,47)
        paint.drawLine(47,47,53,50)
    paint.end()
    return QIcon(pix)


def logo():
    pix = QPixmap(128, 128)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(ACCENT))
    p.drawRoundedRect(QRectF(3, 3, 122, 122), 29, 29)
    p.setPen(QPen(QColor("#2a2836"), 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(29, 41, 63, 51), 5, 5)
    p.setBrush(QColor(ACCENT))
    p.drawRoundedRect(QRectF(40, 31, 61, 49), 5, 5)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#2a2836"))
    path = QPainterPath(QPointF(62, 44))
    path.lineTo(81, 55)
    path.lineTo(62, 67)
    path.closeSubpath()
    p.drawPath(path)
    p.end()
    return QIcon(pix)


def label(text="", style=""):
    result = QLabel(text)
    result.setTextFormat(Qt.PlainText)
    if style:
        result.setObjectName(style)
    return result


def button(text, name=None, style="quiet", tip="", color=None):
    result = QPushButton(text)
    result.setObjectName(style)
    if name:
        result.setIcon(icon(name, color or ("#262535" if style == "primary" else FG)))
        result.setIconSize(QSize(19, 19))
    if tip:
        result.setToolTip(tip)
        result.setAccessibleName(tip)
    result.setCursor(Qt.PointingHandCursor)
    result.setFocusPolicy(Qt.TabFocus)
    return result


def row(parent=None, gap=8):
    layout = QHBoxLayout(parent)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(gap)
    return layout


def stamp(ms):
    seconds = max(0, int(ms)) // 1000
    h, remainder = divmod(seconds, 3600)
    m, s = divmod(remainder, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class Cover(QWidget):
    def __init__(self):
        super().__init__()
        self.picture = QPixmap(str(ASSETS / "coast.jpg"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(38, 28, 34, 34)
        layout.setSpacing(11)
        layout.addStretch()
        self.title = label("", "coverTitle")
        self.note = label("", "coverNote")
        self.note.setWordWrap(True)
        self.action = button("选择媒体文件夹", "folder-open", "primary")
        layout.addWidget(self.title)
        layout.addWidget(self.note)
        layout.addSpacing(5)
        layout.addWidget(self.action, 0, Qt.AlignLeft)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        area = QRectF(self.rect())
        if not self.picture.isNull() and area.height():
            source = QRectF(self.picture.rect())
            scale = max(area.width()/source.width(), area.height()/source.height())
            w, h = area.width()/scale, area.height()/scale
            p.drawPixmap(area, self.picture, QRectF((source.width()-w)/2,
                         (source.height()-h)/2, w, h))
        shade = QLinearGradient(0, 0, 0, self.height())
        shade.setColorAt(0, QColor(12, 17, 30, 8))
        shade.setColorAt(.52, QColor(12, 17, 30, 55))
        shade.setColorAt(1, QColor(12, 17, 30, 218))
        p.fillRect(area, shade)
        p.end()


class Photograph(QWidget):
    def __init__(self):
        super().__init__()
        self.picture = QPixmap()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0c0f16"))
        if not self.picture.isNull():
            size = self.picture.size().scaled(self.size(), Qt.KeepAspectRatio)
            area = QRectF(0, 0, size.width(), size.height())
            area.moveCenter(QRectF(self.rect()).center())
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(area, self.picture, QRectF(self.picture.rect()))
        p.end()


class Timeline(QWidget):
    seek = Signal(int)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(27)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("视频进度，点击金色标记跳到收藏时间点")
        self.duration = self.position = 0
        self.marks = []
        self.dragging = False

    def at(self, ms):
        return 7 + max(1, self.width() - 14) * min(1, ms/max(1,self.duration))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = self.height() / 2
        for color, end in [("#444b60", self.width()-7), (ACCENT, self.at(self.position))]:
            p.setPen(QPen(QColor(color), 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(7,y), QPointF(end,y))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffda78"))
        for ms in self.marks:
            p.drawRoundedRect(QRectF(self.at(ms)-1.5, y-6, 3, 12), 1, 1)
        p.setBrush(QColor(FG))
        p.drawEllipse(QPointF(self.at(self.position),y), 5, 5)
        p.end()

    def update_from_mouse(self, x, snap):
        fraction = max(0, min(1, (x-7)/max(1,self.width()-14)))
        pos = int(fraction*self.duration)
        if snap and self.marks:
            near = min(self.marks, key=lambda ms: abs(self.at(ms)-x))
            if abs(self.at(near)-x) < 6:
                pos = near
        self.position = pos
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self.update_from_mouse(event.position().x(), True)

    def mouseMoveEvent(self, event):
        if self.dragging:
            self.update_from_mouse(event.position().x(), False)

    def mouseReleaseEvent(self, event):
        if self.dragging:
            self.dragging = False
            self.update_from_mouse(event.position().x(), True)
            self.seek.emit(self.position)


STYLE = """
QWidget {font-family:"Segoe UI","Microsoft YaHei UI"; font-size:14px; color:#f4f3f5;}
QMainWindow,QDialog,QWidget#body {background:#191d29;}
QFrame#sidebar {background:#141824; border-right:1px solid #34394a;}
QLabel {background:transparent;}
QLabel#wordmark {font-size:23px; font-weight:700;}
QLabel#latin {font-size:13px; color:#b7bed1; font-weight:600;}
QLabel#caption {font-size:12px; color:#aeb5c7;}
QLabel#muted {font-size:14px; color:#b2b9cb;}
QLabel#section {font-size:24px; font-weight:650;}
QLabel#filename {font-size:19px; font-weight:650;}
QLabel#coverTitle {font-size:31px; font-weight:700; color:white;}
QLabel#coverNote {font-size:15px; color:#f1f1f5;}
QLabel#time {font-family:"Consolas","Microsoft YaHei UI"; font-size:13px; color:#c6cbda;}
QPushButton {background:transparent; border:1px solid transparent; border-radius:7px;
             padding:7px 10px; font-weight:500;}
QPushButton:hover,QPushButton:checked {background:#343b50;}
QPushButton:pressed {background:#42495d;}
QPushButton:focus,QComboBox:focus,QListWidget:focus {border:1px solid #ffbd9c;}
QPushButton:disabled {color:#757c90;}
QPushButton#nav {text-align:left; padding:12px 13px; font-size:15px;}
QPushButton#nav:checked {background:#373141; color:#ffd3bd;}
QPushButton#primary {background:#ffbd9c; color:#242331; font-weight:650; padding:10px 16px;}
QPushButton#primary:hover {background:#ffd0b8;}
QPushButton#chip,QPushButton#tag,QComboBox {background:#282e3e; border:1px solid #42495b;
    border-radius:7px; padding:6px 10px;}
QPushButton#chip:hover,QPushButton#tag:hover {background:#394154;}
QPushButton#tag {font-size:12px; color:#cdd6e9; padding:3px 7px;}
QPushButton#transport {background:#384052; border-radius:18px; padding:5px;}
QPushButton#transport:hover {background:#4c5469;}
QPushButton#starred {background:#433742;color:#ffd3b6;}
QFrame#rule {background:#363c4c;max-height:1px;min-height:1px;}
QFrame#libraryTile {background:#222838;border:1px solid #343c4e;border-radius:10px;}
QComboBox {padding-right:12px;}
QComboBox QAbstractItemView,QListWidget,QLineEdit,QMenu {background:#242a39; color:#f4f3f5;
    selection-background-color:#4f4554; border:1px solid #41495c; border-radius:6px;}
QLineEdit {padding:6px;}
QListWidget::item {padding:6px; border-bottom:1px solid #363c4e;}
QToolTip {background:#31384a;color:#fff;border:1px solid #586077;padding:4px;}
QSlider::groove:horizontal {height:4px;background:#424b60;border-radius:2px;}
QSlider::sub-page:horizontal {background:#ffbd9c;border-radius:2px;}
QSlider::handle:horizontal {background:#fff1eb;width:13px;margin:-5px 0;border-radius:6px;}
QScrollBar:vertical {background:#262b39;width:11px;}
QScrollBar::handle:vertical {background:#525c72;min-height:20px;border-radius:4px;}
"""
