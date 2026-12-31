from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtMultimedia import QVideoFrame
from PySide6.QtWidgets import (QApplication, QFrame, QMenu, QSizePolicy, QSlider,
                               QStackedWidget, QVBoxLayout, QWidget)

from collection_gallery import CollectionGallery
from rankings import Rankings
from widgets import ASSETS, Cover, Photograph, Timeline, button, icon, label, row


class VideoCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.frame = QVideoFrame()
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setMouseTracking(True)

    def present(self, frame):
        if frame.isValid():
            self.frame = QVideoFrame(frame)
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#090a0c"))
        if self.frame.isValid():
            options = QVideoFrame.PaintOptions()
            options.aspectRatioMode = Qt.KeepAspectRatio
            options.backgroundColor = QColor("#090a0c")
            self.frame.paint(p,QRectF(self.rect()),options)
        p.end()


def build_player(w):
    body = QWidget(objectName="body")
    w.setCentralWidget(body)
    shell = row(body,0)
    w.side = QFrame(objectName="rail")
    rail = QVBoxLayout(w.side)
    rail.setContentsMargins(7,11,7,9)
    rail.setSpacing(7)
    w.rail_buttons = []
    def rail_button(text,glyph,slot):
        b = button("",glyph,"railButton", text)
        b.setIconSize(QSize(22,22))
        b.setFixedHeight(42)
        b.clicked.connect(slot)
        rail.addWidget(b)
        w.rail_buttons.append((b,text,glyph))
        return b
    w.expand_btn = rail_button("展开侧栏","panel-left-open",w.toggle_rail)
    rail.addSpacing(14)
    w.nav = {}
    for m,title,glyph in (("all","随机浏览","shuffle"),("stars","整条收藏","star"),
                          ("marks","收藏时间点","bookmark"),("rank","排行榜","chart-no-axes-column-increasing")):
        w.nav[m] = rail_button(title,glyph,lambda _,k=m:w.navigate(k))
        w.nav[m].setCheckable(True)
    rail.addSpacing(7)
    w.filter_btn = rail_button("限制","list-filter",w.filter_menu)
    w.filter_btn.setCheckable(True)
    w.back_collection = rail_button("返回收藏页","chevron-left",lambda: w.navigate(w.mode))
    rail.addStretch()
    w.disk_name = label("", "railNote")
    w.disk_name.setWordWrap(True)
    rail.addWidget(w.disk_name)
    w.count = label("", "railNote")
    rail.addWidget(w.count)
    rail_button("快捷键","keyboard",w.help)
    rail_button("媒体库设置","settings",w.settings)
    shell.addWidget(w.side)

    w.pages = QStackedWidget()
    shell.addWidget(w.pages,1)
    w.pane = QWidget(objectName="playerPane")
    area = QVBoxLayout(w.pane)
    area.setContentsMargins(0,0,0,0)
    w.stage = QStackedWidget()
    area.addWidget(w.stage)
    w.cover,w.photo,w.video = Cover(),Photograph(),VideoCanvas()
    w.cover.action.clicked.connect(w.cover_action)
    for view in (w.cover,w.photo,w.video):
        w.stage.addWidget(view)
        view.setMouseTracking(True)
    w.pages.addWidget(w.pane)
    w.ranking = Rankings()
    w.ranking.chosen.connect(w.ranked_play)
    w.pages.addWidget(w.ranking)
    w.gallery = CollectionGallery(w)
    w.pages.addWidget(w.gallery)

    w.controls = QFrame(w.pane,objectName="overlay")
    w.controls.setAttribute(Qt.WA_StyledBackground)
    outer = QVBoxLayout(w.controls)
    outer.setContentsMargins(17,6,17,3)
    outer.setSpacing(0)
    info = row(gap=8)
    w.name = label("", "clipTitle")
    w.name.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Preferred)
    info.addWidget(w.name)
    w.tagbar = row(gap=4)
    info.addLayout(w.tagbar)
    info.addStretch()
    outer.addLayout(info)
    w.timeline = Timeline()
    w.timeline.setFixedHeight(17)
    w.timeline.seek.connect(w.seek)
    outer.addWidget(w.timeline)
    bar = row(gap=3)
    def action(name, glyph, tip, slot):
        b = button("",glyph,"playerButton",tip)
        b.setFixedSize(34,32)
        b.setIconSize(QSize(20,20))
        b.clicked.connect(slot)
        setattr(w,name,b)
        bar.addWidget(b)
        return b
    action("flag","star","收藏时间点  B",w.bookmark)
    action("prev_btn","chevron-left","上一条  ←",w.previous)
    action("play_btn","play","播放 / 暂停  空格",w.play_pause)
    action("next_btn","chevron-right","下一条  →",w.next)
    action("star","star","收藏整条视频或图片  S",w.favorite)
    action("jump_btn","shuffle","当前视频换一段  R",w.reroll)
    action("file_btn","folder-search","打开文件位置  Ctrl+E",w.open_location)
    bar.addStretch()
    w.pos,w.end = label("0:00","time"),label("0:00","time")
    w.slash = label(" / ","time")
    for lbl in (w.pos,w.slash,w.end):
        bar.addWidget(lbl)
    bar.addSpacing(8)
    action("mute_btn","volume-2","静音或恢复  M",w.mute)
    w.vol = QSlider(Qt.Horizontal)
    w.vol.setFixedWidth(66)
    w.vol.setRange(0,100)
    w.vol.setValue(round(w.audio.volume()*100))
    w.vol.setToolTip("音量")
    w.vol.valueChanged.connect(w.volume)
    bar.addWidget(w.vol)
    bar.addSpacing(6)
    action("full_btn","maximize","切换全屏  F",w.fullscreen)
    outer.addLayout(bar)
    w.controls.hide()
    w.apply_rail()
    w.update_header()
    w.mute_icon()


def set_rail(w):
    scheme = QApplication.styleHints().colorScheme()
    dark = scheme == Qt.ColorScheme.Dark
    if scheme == Qt.ColorScheme.Unknown:
        dark = QApplication.palette().color(QPalette.Window).lightness()<128
    bg,fg = ("#131416","#eeeff2") if dark else ("#fafaf9","#292a30")
    hover,selected = ("#2b2c30","#453934") if dark else ("#ebebea","#f1dfd2")
    w.side.setFixedWidth(177 if w.expanded else 58)
    w.side.setStyleSheet(f"""
        QFrame#rail {{background:{bg};}}
        QPushButton#railButton {{background:transparent; color:{fg};padding:0 2px;border-radius:10px;
            text-align:{'left' if w.expanded else 'center'};}}
        QPushButton#railButton:hover {{background:{hover};}}
        QPushButton#railButton:checked {{background:{selected};}}
        QLabel#railNote {{font-size:11px;color:{fg};}}
    """)
    for b,text,glyph in w.rail_buttons:
        if b is w.expand_btn:
            text = "收起侧栏" if w.expanded else "展开侧栏"
            glyph = "panel-left-close" if w.expanded else "panel-left-open"
        b.setIcon(icon(glyph,fg))
        b.setText("  "+text if w.expanded else "")
        b.setToolTip(text)
        b.setAccessibleName(text)
    w.disk_name.setVisible(w.expanded)
    w.count.setVisible(w.expanded)


def fill_tags(w, parts):
    while w.tagbar.count():
        b = w.tagbar.takeAt(0).widget()
        if b:
            b.hide()
            b.deleteLater()
    fm = w.name.fontMetrics()
    w.name.setMaximumWidth(max(90,int(w.pane.width()*.40)))
    space = w.pane.width()-min(w.name.maximumWidth(),fm.horizontalAdvance(w.name.text()))-72
    for i,tag in enumerate(parts):
        needed = min(190, fm.horizontalAdvance("#"+tag)+18)
        if needed + (46 if i+1<len(parts) else 0) > space:
            more = button("+"+str(len(parts)-i),style="overlayTag")
            menu=QMenu(more)
            for t in parts[i:]:
                menu.addAction("#"+t,lambda checked=False,t=t:w.filter_tag(t))
            more.setMenu(menu)
            w.tagbar.addWidget(more)
            break
        b = button(fm.elidedText("#"+tag,Qt.ElideRight,needed-10),style="overlayTag",tip=tag)
        b.clicked.connect(lambda checked=False,t=tag:w.filter_tag(t))
        w.tagbar.addWidget(b)
        space-=needed+4


PLAYER_STYLE = """
QWidget#playerPane {background:#090a0c;}
QFrame#overlay {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,
    stop:0 rgba(20,21,23,0),stop:0.30 rgba(23,24,27,162),stop:1 rgba(18,19,22,224));}
QPushButton#playerButton {padding:0;background:transparent;border-radius:6px;}
QPushButton#playerButton:hover {background:rgba(255,255,255,42);}
QPushButton#overlayTag {background:rgba(35,36,40,115);color:#f0f1f4;
    font-size:12px;padding:1px 5px;border:0;border-radius:4px;}
QPushButton#overlayTag:hover {background:rgba(105,105,108,175);}
QLabel#clipTitle {font-size:15px;font-weight:600;color:white;}
QLabel#time {color:#e4e4e5;}
QWidget#ranking,QWidget#rankBody,QScrollArea {background:#1b1c20;}
QLabel#rankSub {font-size:18px;color:#ffdfbb;font-weight:600;}
QLabel#rankTitle {font-size:13px;color:#f5f5f6;}
QLabel#rankMetric {font-size:13px;color:#e0c5a9;}
"""

