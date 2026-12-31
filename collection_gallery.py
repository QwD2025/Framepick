"""Three-column, virtualized contact sheet for saved files and saved moments."""
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import (QAbstractListModel, QByteArray, QBuffer, QIODevice, QModelIndex,
                            QObject, QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import QColor, QFont, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (QAbstractItemView, QInputDialog, QListView,
                               QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from widgets import button, icon, label, row, stamp, star_icon


def identity(item):
    return item["media"], item["ms"]


class CoverDecoder(QObject):
    """Generate a missing still for old entries without opening the main player."""
    ready = Signal(object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.jobs = OrderedDict()
        self.player = self.sink = self.key = None
        self.target = None
        self.timeout = QTimer(self, singleShot=True, interval=3200)
        self.timeout.timeout.connect(self.finish)

    def request(self, key, path):
        if key != self.key and key not in self.jobs:
            self.jobs[key] = path
            QTimer.singleShot(0,self,self.advance)

    def advance(self):
        if self.player or not self.jobs:
            return
        self.key, path = self.jobs.popitem(last=True)
        p = self.player = QMediaPlayer(self)
        self.target = None
        self.sink = QVideoSink(p)
        self.sink.videoFrameChanged.connect(self.frame)
        p.setVideoSink(self.sink)
        p.mediaStatusChanged.connect(self.status)
        p.errorOccurred.connect(self.failed)
        self.timeout.start()
        p.setSource(QUrl.fromLocalFile(str(path)))
        p.play()

    def failed(self, *_):
        if self.sender() is self.player:
            self.finish()

    def status(self, state):
        if self.sender() is not self.player or not self.player or self.target is not None:
            return
        if state in (QMediaPlayer.LoadedMedia,QMediaPlayer.BufferedMedia) and self.player.duration()>0:
            d = self.player.duration()
            ms = self.key[1]
            self.target = min(d-1,ms if ms is not None else min(d//4,30000))
            self.player.setPosition(self.target)

    def frame(self, frame):
        if self.sender() is not self.sink or self.target is None or not frame.isValid():
            return
        begin = frame.startTime()//1000
        finish = frame.endTime()//1000
        if begin >= 0 and (begin > self.target+1200 or max(finish,begin+150)<self.target):
            return
        image = frame.toImage()
        if not image.isNull():
            self.finish(image.scaled(720,405,Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def finish(self, image=None):
        key = self.key
        self.dispose()
        if key is not None:
            self.ready.emit(key,image)
        QTimer.singleShot(0,self,self.advance)

    def dispose(self):
        self.timeout.stop()
        if self.player:
            self.sink.blockSignals(True)
            self.player.blockSignals(True)
            self.player.deleteLater()
        self.player = self.sink = self.key = None

    def clear(self):
        self.jobs.clear()
        self.dispose()


class Cards(QAbstractListModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        r = self.rows[index.row()]
        if role in (Qt.DisplayRole,Qt.AccessibleTextRole):
            return r["title"] or Path(r["rel"]).name
        if role == Qt.ToolTipRole:
            return r["rel"] + ("   "+stamp(r["ms"]) if r["ms"] is not None else "")
        return None

    def replace(self,rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


def card_rects(rect):
    cover = rect.adjusted(7,5,-7,0)
    cover.setHeight(round(cover.width()*9/16))
    star = QRect(cover.right()-39,cover.bottom()+4,40,40)
    return cover,star


class CardPainter(QStyledItemDelegate):
    def __init__(self,gallery):
        super().__init__(gallery)
        self.gallery = gallery
        self.empty_star = icon("star","#9298a6")
        self.gold = star_icon(False,True)

    def sizeHint(self,option,index):
        size = self.gallery.view.gridSize()
        return size if size.isValid() else QSize(260,207)

    def paint(self,p,opt,index):
        r = index.model().rows[index.row()]
        key = identity(r)
        saved = key not in self.gallery.off
        cover,star = card_rects(opt.rect)
        p.save()
        p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(cover.toRectF(),8,8)
        p.setClipPath(path)
        p.fillRect(cover,QColor("#101114"))
        pix = self.gallery.preview(r)
        if pix and not pix.isNull():
            size = pix.size().scaled(cover.size(),Qt.KeepAspectRatio)
            dest = QRect(QPoint(),size)
            dest.moveCenter(cover.center())
            p.drawPixmap(dest,pix)
        else:
            icon("image" if r["kind"]=="image" else "film","#77808a").paint(p,
                cover.center().x()-15,cover.center().y()-15,30,30)
        if not saved:
            p.fillRect(cover,QColor(12,13,16,95))
        badge = "离线" if not self.gallery.online(r) else ""
        if r["ms"] is not None:
            badge = "  ".join(filter(None,(badge,stamp(r["ms"]))))
        if badge:
            font = QFont(opt.font)
            font.setPixelSize(12)
            p.setFont(font)
            width = p.fontMetrics().horizontalAdvance(badge)+14
            box = QRect(cover.right()-width-7,cover.bottom()-28,width,21)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(15,17,20,210))
            p.drawRoundedRect(box,4,4)
            p.setPen(Qt.white)
            p.drawText(box,Qt.AlignCenter,badge)
        p.setClipping(False)
        if opt.state & QStyle.State_HasFocus:
            p.setPen(QPen(QColor("#d4ac91"),1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(cover.adjusted(0,0,-1,-1),8,8)
        font = QFont(opt.font)
        font.setPixelSize(15)
        font.setWeight(QFont.DemiBold)
        p.setFont(font)
        title = r["title"] or Path(r["rel"]).stem
        rect = QRect(cover.left(),cover.bottom()+6,cover.width()-44,23)
        p.setPen(QColor("#f0f0ef" if saved else "#a4a5ad"))
        p.drawText(rect,Qt.AlignLeft|Qt.AlignVCenter,p.fontMetrics().elidedText(title,Qt.ElideRight,rect.width()))
        folder = Path(r["rel"]).parent
        subtitle = (Path(r["rel"]).name if r["title"] else
                    (" / ".join(folder.parts) if folder.parts else "媒体库根目录"))
        font.setPixelSize(12)
        font.setWeight(QFont.Normal)
        p.setFont(font)
        p.setPen(QColor("#abb0bc"))
        rect.translate(0,22)
        p.drawText(rect,Qt.AlignLeft|Qt.AlignVCenter,p.fontMetrics().elidedText(subtitle,Qt.ElideMiddle,rect.width()))
        (self.gold if saved else self.empty_star).paint(p,star.center().x()-11,star.center().y()-11,22,22)
        p.restore()


class CardView(QListView):
    def __init__(self,gallery):
        super().__init__()
        self.gallery = gallery
        self.pressed_key = None
        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setSpacing(0)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.verticalScrollBar().rangeChanged.connect(self.scroll_range)
        self.scroll_range(0,0)
        self.setMouseTracking(True)
        self.setAccessibleName("收藏封面列表，每行三项。回车打开，S 切换收藏。")

    def scroll_range(self, low, high):
        color = "#515866" if high>low else "transparent"
        self.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical {background:transparent;width:9px;}"
            f"QScrollBar::handle:vertical {{background:{color};min-height:20px;border-radius:4px;}}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0px;}")

    def resizeEvent(self,event):
        super().resizeEvent(event)
        width = max(60,(self.viewport().width()-2)//3)
        self.setGridSize(QSize(width,round((width-14)*9/16)+70))

    def hit(self,pos):
        index = self.indexAt(pos)
        if not index.isValid():
            return None,None
        cover,star = card_rects(self.visualRect(index))
        part = "star" if star.contains(pos) else "cover" if cover.contains(pos) else None
        return index,part

    def mousePressEvent(self,event):
        index,part = self.hit(event.position().toPoint())
        if event.button()==Qt.LeftButton and index is not None and part:
            self.setFocus(Qt.MouseFocusReason)
            self.setCurrentIndex(index)
            self.pressed_key = (identity(self.model().rows[index.row()]),part)
            event.accept()
            return
        self.pressed_key = None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self,event):
        pressed,self.pressed_key = self.pressed_key,None
        index,part = self.hit(event.position().toPoint())
        if pressed and event.button()==Qt.LeftButton:
            if index is not None and pressed==(identity(self.model().rows[index.row()]),part):
                self.gallery.act(index.row(),part)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self,event):
        # Native double clicks replace the second press. Let a second star click restore it.
        index,part = self.hit(event.position().toPoint())
        if part=="star":
            self.mousePressEvent(event)
        else:
            super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self,event):
        _,part = self.hit(event.position().toPoint())
        self.viewport().setCursor(Qt.PointingHandCursor if part else Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Return,Qt.Key_Enter):
            self.gallery.act(self.currentIndex().row(),"cover")
        elif event.key()==Qt.Key_F2:
            self.gallery.rename()
        else:
            super().keyPressEvent(event)


class CollectionGallery(QWidget):
    def __init__(self,window):
        super().__init__(objectName="collectionGallery")
        self.window = window
        self.scope = None
        self.off = {}
        self.cache = OrderedDict()
        self.unreadable = set()
        self.decoder = CoverDecoder(self)
        self.decoder.ready.connect(self.decoded)
        self.model = Cards(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(21,22,21,10)
        layout.setSpacing(13)
        header = row(gap=10)
        self.title = label("","section")
        self.count = label("","muted")
        header.addWidget(self.title)
        header.addWidget(self.count)
        header.addStretch()
        self.edit = button("命名","pencil")
        self.edit.clicked.connect(self.rename)
        header.addWidget(self.edit)
        self.refresh = button("刷新","refresh-cw","chip","刷新列表，移除已取消的收藏  F5")
        self.refresh.clicked.connect(window.refresh_requested)
        header.addWidget(self.refresh)
        self.shuffle = button("随机播放","shuffle","primary")
        self.shuffle.clicked.connect(lambda:window.play_collection(None))
        header.addWidget(self.shuffle)
        layout.addLayout(header)
        self.view = CardView(self)
        self.view.setModel(self.model)
        self.view.setItemDelegate(CardPainter(self))
        self.view.selectionModel().currentChanged.connect(self.selection_changed)
        self.view.setStyleSheet("QListView {background:transparent;border:none;outline:none;}")
        layout.addWidget(self.view,1)
        self.empty = label("","muted")
        self.empty.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.empty,1)
        self.note = label("","caption")
        layout.addWidget(self.note)

    def clear(self):
        self.decoder.clear()
        self.off.clear()
        self.cache.clear()
        self.unreadable.clear()
        self.scope = None

    def online(self,item):
        return bool(self.window.root and item["available"])

    def sync(self, fresh=False):
        w = self.window
        scope = (w.lib["id"] if w.lib else None,w.mode)
        if fresh or self.scope != scope:
            self.clear()
        self.scope = scope
        marks = w.mode=="marks"
        old_idx = self.view.currentIndex().row()
        selected = identity(self.model.rows[old_idx]) if 0<=old_idx<len(self.model.rows) else None
        scroll = self.view.verticalScrollBar().value()
        rows = w.catalogue.collection(scope[0],w.mode) if w.lib else []
        by_key = {identity(r):r for r in rows}
        for key,(removed,_) in self.off.items():
            r = dict(removed)
            current = w.entries.get(r["media"])
            if current:
                r["rel"] = current["rel"]
            r["available"] = current is not None
            by_key[key] = r
        visible = [r for r in by_key.values() if w.allowed(r)]
        visible.sort(key=(lambda r:-r["id"]) if marks else (lambda r:(r["rel"].casefold(),r["id"])))
        self.title.setText("收藏时间点" if marks else "整条收藏")
        self.edit.setVisible(marks)
        self.model.replace(visible)
        self.view.setVisible(bool(visible))
        self.empty.setVisible(not visible)
        self.empty.setText("当前限制下没有收藏" if rows and not visible else
            ("播放视频时按 B 收藏时间点" if marks else "浏览视频或图片时按 S 收藏整条媒体"))
        self.selection_changed()
        if selected:
            for i,r in enumerate(visible):
                if identity(r)==selected:
                    self.view.setCurrentIndex(self.model.index(i))
                    break
        self.view.verticalScrollBar().setValue(scroll)
        self.update_status()

    def update_status(self):
        saved = [r for r in self.model.rows if identity(r) not in self.off]
        self.count.setText(f"{len(saved)} 项")
        self.shuffle.setEnabled(any(self.online(r) for r in saved))
        self.note.setText("点击空心星可恢复，刷新后移除已取消的项目" if self.off else
                          "点击封面打开，点击星标取消收藏")
        self.selection_changed()

    def selection_changed(self,*_):
        i = self.view.currentIndex().row()
        self.edit.setEnabled(0<=i<len(self.model.rows) and identity(self.model.rows[i]) not in self.off)

    def act(self,index,part):
        if not 0<=index<len(self.model.rows):
            return
        r = self.model.rows[index]
        key = identity(r)
        if part=="cover":
            if key not in self.off and self.online(r):
                self.window.play_collection(r)
            return
        if key in self.off:
            original,picture = self.off[key]
            r["id"] = self.window.catalogue.restore_card(original,picture)
            del self.off[key]
        else:
            picture = self.window.catalogue.unsave_card(r)
            self.off[key] = (dict(r),picture)
        self.window.collection_changed(r)
        self.model.dataChanged.emit(self.model.index(index),self.model.index(index))
        self.update_status()

    def rename(self):
        i = self.view.currentIndex().row()
        if not 0<=i<len(self.model.rows):
            return
        r = self.model.rows[i]
        if r["ms"] is None or identity(r) in self.off:
            return
        name,ok = QInputDialog.getText(self,"命名时间点","名称",text=r["title"])
        if ok:
            with self.window.catalogue.db as db:
                db.execute("UPDATE marks SET title=? WHERE media=? AND ms=?",
                           (name.strip(),r["media"],r["ms"]))
            r["title"] = name.strip()
            self.window.refresh_marks()
            self.model.dataChanged.emit(self.model.index(i),self.model.index(i))

    def cache_pix(self,key,pix):
        self.cache[key] = pix
        self.cache.move_to_end(key)
        while len(self.cache)>72:
            self.cache.popitem(last=False)

    def preview(self,r):
        key = identity(r)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        if key in self.unreadable:
            return None
        db = self.window.catalogue.db
        pix = QPixmap()
        if r["kind"]=="image" and self.online(r):
            reader = QImageReader(str(self.window.root / r["rel"]))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(720,405,Qt.KeepAspectRatio))
            pix = QPixmap.fromImage(reader.read())
        elif r["kind"]=="video":
            if key in self.off and r["ms"] is not None:
                blob = self.off[key][1]
            else:
                stored = (db.execute("SELECT cover FROM watch WHERE media=?", (r["media"],))
                          if r["ms"] is None else db.execute("SELECT picture FROM marks WHERE id=?",(r["id"],)))
                row = stored.fetchone()
                blob = row[0] if row else None
            if blob:
                pix.loadFromData(blob)
            if pix.isNull() and self.online(r):
                self.decoder.request(key,self.window.root / r["rel"])
                return None
        if pix.isNull():
            self.unreadable.add(key)
            return None
        self.cache_pix(key,pix)
        return pix

    def decoded(self,key,image):
        if image is None:
            self.unreadable.add(key)
            return
        self.cache_pix(key,QPixmap.fromImage(image))
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.WriteOnly)
        if image.save(buf,"JPG",84):
            mid,ms = key
            blob = bytes(data)
            with self.window.catalogue.db as db:
                if ms is None:
                    db.execute("""INSERT INTO watch(media,cover) VALUES(?,?)
                               ON CONFLICT(media) DO UPDATE SET cover=excluded.cover""",(mid,blob))
                elif key in self.off:
                    self.off[key] = (self.off[key][0],blob)
                else:
                    db.execute("UPDATE marks SET picture=? WHERE media=? AND ms=?",(blob,mid,ms))
        self.view.viewport().update()
