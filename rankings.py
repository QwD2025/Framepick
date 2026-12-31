import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from widgets import button, icon, label, row, stamp


class WatchVisit:
    """Accumulate advancing playback for one visit, including across pauses and seeks."""
    def __init__(self):
        self.elapsed = 0.0
        self.saved = 0
        self.counted = False
        self.origin = None

    def anchor(self, position, now=None):
        self.origin = (position, time.monotonic() if now is None else now)

    def sample(self, position, now=None):
        now = time.monotonic() if now is None else now
        if self.origin is not None:
            pos, start = self.origin
            delta, wall = position - pos, (now - start) * 1000
            if 0 < delta <= wall + 350:
                self.elapsed += max(0, min(delta, wall))
        self.anchor(position, now)

    def persist(self, catalogue, mid, final=False):
        total = int(self.elapsed)
        increment = total - self.saved
        new_view = not self.counted and total >= 5000
        if increment and (final or increment >= 2000 or new_view):
            with catalogue.db:
                catalogue.db.execute("""
                    INSERT INTO watch(media,ms,views) VALUES(?,?,?)
                    ON CONFLICT(media) DO UPDATE SET ms=ms+excluded.ms,views=views+excluded.views
                """, (mid, increment, int(new_view)))
            self.saved = total
            self.counted |= new_view


class RankColumn(QWidget):
    chosen = Signal(int)
    def __init__(self, title, metric):
        super().__init__()
        self.metric = metric
        self.rows = []
        self.offset = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(12)
        layout.addWidget(label(title, "rankSub"))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)

    def fill(self, rows, db):
        self.rows = rows
        self.db = db
        self.offset = 0
        body = QWidget(objectName="rankBody")
        self.cards = QVBoxLayout(body)
        self.cards.setContentsMargins(0,0,9,0)
        self.cards.setSpacing(13)
        self.cards.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(body)
        if not rows:
            text = "播放过的视频会出现在这里" if self.metric=="ms" else "单次观看满 5 秒后计入次数"
            self.cards.addWidget(label(text,"muted"))
        self.more = None
        self.append_page()

    def append_page(self):
        if self.more:
            self.cards.removeWidget(self.more)
            self.more.deleteLater()
            self.more = None
        for i in range(self.offset, min(self.offset+12, len(self.rows))):
            item = self.rows[i]
            cover = self.db.execute("SELECT cover FROM watch WHERE media=?", (item["id"],)).fetchone()
            pix = QPixmap()
            if cover and cover[0]:
                pix.loadFromData(cover[0])
            name = Path(item["rel"]).stem
            tile = CoverButton(pix, i+1)
            tile.setToolTip(item["rel"])
            tile.setAccessibleName("播放 " + name)
            tile.clicked.connect(lambda _, mid=item["id"]: self.chosen.emit(mid))
            self.cards.addWidget(tile)
            caption = row()
            title = label(name, "rankTitle")
            title.setToolTip(name)
            title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            caption.addWidget(title,1)
            value = stamp(item["ms"]) if self.metric=="ms" else f"{item['views']} 次"
            caption.addWidget(label(value,"rankMetric"))
            self.cards.addLayout(caption)
            self.cards.addSpacing(5)
        self.offset = min(self.offset+12,len(self.rows))
        if self.offset<len(self.rows):
            self.more = button("显示更多")
            self.more.clicked.connect(self.append_page)
            self.cards.addWidget(self.more)


class CoverButton(QPushButton):
    def __init__(self, pix, index):
        super().__init__()
        self.photo = pix
        self.index = index
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(125)
        self.setMaximumHeight(215)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)

    def sizeHint(self):
        return QSize(360,178)

    def paintEvent(self,event):
        from PySide6.QtGui import QPainter,QColor,QFont
        from PySide6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(),QColor("#23252b"))
        if not self.photo.isNull():
            source = QRectF(self.photo.rect())
            factor = max(self.width()/source.width(), self.height()/source.height())
            w,h = self.width()/factor, self.height()/factor
            p.drawPixmap(QRectF(self.rect()),self.photo,QRectF((source.width()-w)/2,(source.height()-h)/2,w,h))
        else:
            icon("film").paint(p,self.rect().center().x()-15,self.rect().center().y()-15,30,30)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(16,18,23,192))
        p.drawRoundedRect(9,9,34,22,6,6)
        p.setPen(Qt.white)
        p.drawText(9,9,34,22,Qt.AlignCenter,str(self.index))
        if self.underMouse() or self.hasFocus():
            p.setPen(QColor("#ffd38d"))
            p.setBrush(Qt.NoBrush)
            p.drawRect(self.rect().adjusted(0,0,-1,-1))


class Rankings(QWidget):
    chosen = Signal(int)
    def __init__(self):
        super().__init__(objectName="ranking")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(29,24,25,16)
        outer.setSpacing(20)
        outer.addWidget(label("排行榜", "section"))
        cols = row(gap=25)
        self.duration = RankColumn("观看时长", "ms")
        self.count = RankColumn("观看次数", "views")
        for col in (self.duration,self.count):
            col.chosen.connect(self.chosen)
            cols.addWidget(col,1)
        outer.addLayout(cols,1)

    def refresh(self, window):
        rows = []
        if window.lib and window.root:
            rows = [r for r in window.catalogue.db.execute("""
                SELECT m.id,m.rel,m.kind,w.ms,w.views FROM watch w JOIN media m ON w.media=m.id
                WHERE m.lib=? AND m.available AND m.kind='video' AND w.ms>0
            """, (window.lib["id"],)) if window.allowed(r)]
        for col in (self.duration,self.count):
            ordered = sorted((r for r in rows if r[col.metric]>0),
                             key=lambda r:(-r[col.metric],r["rel"].casefold(),r["id"]))
            col.fill(ordered,window.catalogue.db)

