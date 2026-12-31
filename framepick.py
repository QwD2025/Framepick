from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")
from PySide6.QtCore import (QBuffer, QByteArray, QEvent, QIODevice, QObject, QSize, Qt,
                            QStandardPaths, QTimer, QUrl, Signal, QLockFile)
from PySide6.QtGui import QFont, QImageReader, QKeySequence, QPixmap, QShortcut, QCursor
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtWidgets import (QApplication, QFileDialog, QMenu, QMainWindow, QMessageBox)

from player_ui import build_player, set_rail, fill_tags, PLAYER_STYLE
from rankings import WatchVisit
from file_location import select_in_explorer
from dialogs import Settings
from library import Catalogue, Deck, locate, random_start, scan
from widgets import STYLE, icon, logo, stamp, star_icon


class ScanEvents(QObject):
    progress = Signal(int, int)
    done = Signal(int, int, int, str)


class Window(QMainWindow):
    def __init__(self, catalogue):
        super().__init__()
        self.catalogue = catalogue
        self.lib = catalogue.library()
        self.root = None
        self.mode = "all"
        self.tag = None
        self.subfolder = ""
        self.kind_filter = ""
        self.expanded = False
        self.external = None
        self.visit = None
        self.sink = None
        self.thumbnail_pending = []
        self.active_mark = None
        self.entries = {}
        self.marks = []
        self.history = []
        self.cursor = -1
        self.deck = Deck()
        self.failed = set()
        self.player = None
        self.pending = None
        self.current = None
        self.ratio = int(catalogue.setting("ratio", "65"))
        self.audio = QAudioOutput(self)
        self.audio.setVolume(int(catalogue.setting("volume", "55"))/100)
        self.audio.setMuted(catalogue.setting("mute") == "1")
        self.scan_serial = 0
        self.worker = None
        self.closing = False
        self.press = None
        self.last_wheel = 0
        self.events = ScanEvents(self)
        self.events.progress.connect(self.on_progress)
        self.events.done.connect(self.on_scan_done)
        self.refresh_timer = QTimer(self, singleShot=True, interval=350)
        self.refresh_timer.timeout.connect(self.reload)
        self.hover_timer = QTimer(self, interval=100)
        self.hover_timer.timeout.connect(self.hover_controls)
        self.bad_timer = QTimer(self, singleShot=True, interval=1100)
        self.bad_timer.timeout.connect(self.next)
        self.setWindowTitle("拾帧 Framepick")
        self.setWindowIcon(logo())
        self.resize(1180,650)
        self.setMinimumSize(850,565)
        self.build()
        self.shortcuts()
        self.gesture_targets = [self.stage, self.photo, self.video]
        QApplication.styleHints().colorSchemeChanged.connect(self.apply_rail)
        QApplication.instance().applicationStateChanged.connect(self.app_state)
        self.hover_timer.start()
        for target in self.gesture_targets:
            target.installEventFilter(self)
        self.drive_timer = QTimer(self, interval=5500)
        self.drive_timer.timeout.connect(self.poll_drive)
        self.drive_timer.start()
        self.open_library()

    def build(self):
        build_player(self)

    def apply_rail(self, *_):
        set_rail(self)

    def toggle_rail(self):
        self.expanded = not self.expanded
        self.apply_rail()

    def navigate(self, mode):
        self.switch(mode)

    def play_page(self):
        return self.pages.currentWidget() is self.pane

    def refresh_listing(self):
        page = self.pages.currentWidget()
        if page is self.gallery:
            self.gallery.sync()
        elif page is self.ranking:
            self.ranking.refresh(self)
        else:
            return False
        return True

    def refresh_requested(self):
        if self.pages.currentWidget() is self.gallery:
            self.gallery.sync(fresh=True)
        self.rescan()

    def star_shortcut(self):
        if self.pages.currentWidget() is self.gallery:
            self.gallery.act(self.gallery.view.currentIndex().row(),"star")
        else:
            self.favorite()

    def escape(self):
        if self.isFullScreen():
            self.fullscreen()
        elif self.play_page() and self.mode in ("stars","marks"):
            self.navigate(self.mode)

    def ranked_play(self, mid):
        if mid not in self.entries or not self.root or not self.allowed(self.entries[mid]):
            return
        self.mode = "all"
        self.pages.setCurrentWidget(self.pane)
        self.reset_feed()
        self.history.append({"id":mid,"ms":0})
        self.cursor = 0
        self.display()

    def shortcuts(self):
        self.playback_keys = []
        for key, func in [("Left",self.previous),("Right",self.next),("Space",self.play_pause),
                ("S",self.star_shortcut),("B",self.bookmark),("R",self.reroll),("F",self.fullscreen),
                ("Escape",self.escape),
                ("M",self.mute),("F5",self.refresh_requested),("Ctrl+E",self.open_location)]:
            shortcut = QShortcut(QKeySequence(key),self,activated=func)
            if key not in ("S","Escape","F5"):
                self.playback_keys.append(shortcut)
            if key=="S":
                shortcut.setAutoRepeat(False)

    def help(self):
        QMessageBox.information(self, "浏览快捷键",
            "← / →     上一条 / 下一条\n空格       播放或暂停\nR            同一视频随机换一段\n"
            "S            收藏整条视频或图片\nB            标记当前时间点\nM            静音或恢复\n"
            "F / Esc    全屏 / 退出全屏\nCtrl+E    打开当前文件位置\nF5          刷新当前列表与媒体库\n\n在画面上横向拖动或滚动滚轮也可切换。")

    def notify(self, text):
        from PySide6.QtWidgets import QToolTip
        QToolTip.showText(self.side.mapToGlobal(self.side.rect().center()),text,self, msecShowTime=2200)

    def update_header(self):
        selected = self.mode
        for shortcut in getattr(self,"playback_keys",()):
            shortcut.setEnabled(self.play_page())
        for m,b in self.nav.items():
            b.setChecked(m == selected)
        self.back_collection.setVisible(self.play_page() and self.mode in ("stars","marks"))
        self.filter_btn.setChecked(bool(self.kind_filter or self.subfolder or self.tag))

    def choose(self):
        folder = QFileDialog.getExistingDirectory(self, "选择媒体文件夹", str(self.root or ""))
        if folder:
            self.lib = self.catalogue.choose(folder)
            self.mode, self.tag = "all", None
            self.subfolder = self.kind_filter = ""
            self.gallery.clear()
            self.pages.setCurrentWidget(self.pane)
            self.open_library()

    def settings(self):
        result = Settings(self).exec()
        if result == 2:
            self.choose()
        elif result == 3:
            self.refresh_requested()

    def open_library(self):
        if self.worker:
            self.worker.set()
            self.worker = None
        self.scan_serial += 1
        self.root = locate(self.lib) if self.lib else None
        if self.lib:
            self.subfolder = self.catalogue.setting(f"branch-{self.lib['id']}")
            self.kind_filter = self.catalogue.setting(f"kind-{self.lib['id']}")
            if self.kind_filter not in ("video","image"):
                self.kind_filter = ""
        if self.root and str(self.root) != self.lib["path"]:
            self.lib = self.catalogue.choose(self.root)
        self.reset_feed()
        self.reload()
        if self.root:
            self.rescan()

    def poll_drive(self):
        if self.lib and locate(self.lib) != self.root:
            self.open_library()

    def rescan(self):
        if self.worker:
            self.notify("正在扫描媒体库")
            return
        if not self.root:
            self.poll_drive()
            return
        self.failed.clear()
        self.scan_serial += 1
        seq = self.scan_serial
        cancel = self.worker = threading.Event()
        lib, root, db = self.lib["id"], self.root, self.catalogue.path
        events = self.events
        def run():
            n = errors = 0
            message = ""
            try:
                n, errors = scan(db,lib,root,cancel,lambda count: events.progress.emit(seq,count))
            except Exception as exc:
                message = str(exc)
            if not cancel.is_set():
                events.done.emit(seq,n,errors,message)
        threading.Thread(target=run,name="library-scan",daemon=True).start()
        self.disk_name.setText("正在检查文件…")
        if not self.current and self.play_page():
            self.empty()

    def on_progress(self, seq, count):
        if seq == self.scan_serial and not self.closing:
            self.disk_name.setText(f"正在扫描  ·  {count} 项")
            if not self.refresh_timer.isActive():
                self.refresh_timer.start()

    def on_scan_done(self, seq, count, errors, message):
        if seq != self.scan_serial or self.closing:
            return
        self.worker = None
        self.refresh_timer.stop()
        self.reload()
        if message or errors:
            self.notify("部分文件未能读取，可在设置中重新扫描")
            self.disk_name.setToolTip(message or f"{errors} 个文件或目录未能读取")

    def reload(self):
        self.entries = {r["id"]:r for r in self.catalogue.items(self.lib["id"])} if self.lib else {}
        self.refresh_marks()
        videos = sum(r["kind"] == "video" for r in self.entries.values())
        self.count.setText(f"{videos} 个视频    /    {len(self.entries)-videos} 张图片"
                           if self.lib else "尚未连接媒体库")
        self.disk_name.setText((self.root.name or str(self.root)) if self.root else
                               ("硬盘离线" if self.lib else "尚未选择文件夹"))
        self.disk_name.setToolTip(str(self.root or (self.lib["path"] if self.lib else "")))
        if self.refresh_listing():
            return
        if self.current and self.current not in self.entries:
            self.reset_feed()
        if not self.current:
            self.next()
        elif self.current in self.entries:
            self.show_info()

    def refresh_marks(self):
        self.marks = self.catalogue.bookmarks(self.lib["id"]) if self.lib else []
        self.timeline.marks = [r["ms"] for r in self.marks if r["media"] == self.current]
        self.timeline.update()
        self.mark_color()

    def release_player(self):
        self.bad_timer.stop()
        if self.visit and self.current:
            if self.player and self.visit.origin:
                self.visit.sample(self.player.position())
            self.visit.persist(self.catalogue,self.current,True)
            self.visit.origin = None
        self.visit = None
        self.pending = None
        if self.sink:
            self.sink.blockSignals(True)
            self.sink = None
        if self.player:
            self.player.blockSignals(True)
            self.player.deleteLater()
            self.player = None
        self.video.frame = QVideoFrame()
        self.thumbnail_pending.clear()

    def reset_feed(self):
        self.release_player()
        self.history.clear()
        self.cursor = -1
        self.current = None
        self.deck = Deck()
        self.external = None
        self.photo.picture = QPixmap()
        self.update_header()

    def switch(self, mode):
        self.gallery.clear()
        self.mode, self.tag = mode, None
        if mode in ("stars","marks"):
            page = self.gallery
        elif mode == "rank":
            page = self.ranking
        else:
            page = self.pane
        self.pages.setCurrentWidget(page)
        self.reset_feed()
        self.controls.hide()
        if not self.refresh_listing():
            self.next()

    def play_collection(self, row):
        if self.pages.currentWidget() is not self.gallery or not self.root:
            return
        if row is not None:
            mid = row["media"]
            if mid not in self.entries or not self.allowed(self.entries[mid]):
                return
            item = {"id":mid,"ms":row["ms"] if row["ms"] is not None else 0}
            if self.mode=="marks":
                item["mark"] = row["id"]
        self.gallery.clear()
        self.pages.setCurrentWidget(self.pane)
        self.reset_feed()
        if row is None:
            self.next()
        else:
            self.history.append(item)
            self.cursor = 0
            self.display()

    def filter_tag(self, tag):
        self.tag = tag
        self.reset_feed()
        self.next()

    def filter_menu(self):
        menu = QMenu(self)
        for title,kind in (("不看视频","image"),("不看图片","video")):
            a = menu.addAction(title)
            a.setCheckable(True)
            a.setChecked(self.kind_filter == kind)
            a.triggered.connect(lambda checked,k=kind:self.set_kind(k if checked else ""))
        menu.addSeparator()
        a = menu.addAction("选定文件夹…" if not self.subfolder else "选定文件夹 · "+self.subfolder)
        a.setEnabled(bool(self.root))
        a.triggered.connect(self.pick_folder)
        if self.kind_filter or self.subfolder or self.tag:
            menu.addAction("清除全部限制",self.clear_filters)
        menu.exec(self.filter_btn.mapToGlobal(self.filter_btn.rect().topRight()))
        self.update_header()

    def set_kind(self, kind):
        self.kind_filter = kind
        self.filters_changed()

    def pick_folder(self):
        path = QFileDialog.getExistingDirectory(self,"限定到媒体库内的文件夹",
                                               str(self.root / self.subfolder))
        if not path:
            return
        try:
            branch = Path(path).resolve().relative_to(self.root.resolve())
        except ValueError:
            self.notify("请选择当前媒体库里的文件夹")
            return
        self.subfolder = branch.as_posix() if branch.parts else ""
        self.filters_changed()

    def clear_filters(self):
        self.tag = None
        self.kind_filter = self.subfolder = ""
        self.filters_changed()

    def filters_changed(self):
        if self.lib:
            self.catalogue.save(f"branch-{self.lib['id']}",self.subfolder)
            self.catalogue.save(f"kind-{self.lib['id']}",self.kind_filter)
        self.reset_feed()
        if not self.refresh_listing():
            self.next()

    def cover_action(self):
        if not self.lib or not self.root:
            self.choose()
        elif self.tag or self.kind_filter or self.subfolder:
            self.clear_filters()
        elif self.mode != "all":
            self.switch("all")
        else:
            self.rescan()

    def empty(self):
        self.release_player()
        self.current = None
        self.stage.setCurrentWidget(self.cover)
        self.controls.hide()
        action = "选择媒体文件夹"
        if not self.lib:
            title, note = "打开你的媒体库", "选一个文件夹，从里面的视频和照片开始随机浏览。"
        elif not self.root:
            title, note = "等待硬盘接入", "重新连接媒体库所在的硬盘，拾帧会自动继续读取。"
            action = "选择其他文件夹"
        elif self.worker and not self.entries:
            title, note, action = "正在寻找第一帧", "发现媒体后即可开始浏览。", ""
        elif self.tag or self.kind_filter or self.subfolder:
            title, note, action = "当前筛选下没有内容", "清除筛选，回到媒体库继续浏览。", "清除筛选"
        elif self.mode in ("stars","marks"):
            title = "暂无可播放的收藏" if self.mode == "stars" else "暂无可播放的时间点"
            note = "浏览时按 S 收藏整条视频或照片。" if self.mode == "stars" else "播放视频时按 B，记下这一刻。"
            action = "回到随机浏览"
        else:
            title, note, action = "暂无可播放的媒体", "将视频或图片放入媒体文件夹，然后重新扫描。", "重新扫描"
        self.cover.title.setText(title)
        self.cover.note.setText(note)
        self.cover.action.setText(action)
        self.cover.action.setVisible(bool(action))
        self.cover.action.setIcon(icon("folder-open" if not self.root else "arrow-right","#262535"))

    def remember(self):
        if self.player and self.pending is None and 0 <= self.cursor < len(self.history):
            ms = self.player.position()
            if self.player.mediaStatus() == QMediaPlayer.EndOfMedia:
                ms = max(0,self.player.duration()-3000)
            self.history[self.cursor]["ms"] = ms

    def draw(self):
        if not self.root:
            return None
        last = self.history[self.cursor] if self.cursor >= 0 else {}
        if self.mode == "marks":
            choices = {r["id"]:r for r in self.marks if r["media"] in self.entries
                       and r["media"] not in self.failed and self.allowed(self.entries[r["media"]])}
            bid = self.deck.draw({"marks":choices},self.ratio,last.get("mark"))
            if bid:
                r = choices[bid]
                return {"id":r["media"],"ms":r["ms"],"mark":bid}
            return None
        groups = {"video":[],"image":[]}
        kind_filter = self.kind_filter
        for mid,r in self.entries.items():
            if (mid not in self.failed and (self.mode != "stars" or r["star"]) and
                (not kind_filter or kind_filter == r["kind"]) and self.allowed(r)):
                groups[r["kind"]].append(mid)
        mid = self.deck.draw(groups,self.ratio,last.get("id"))
        return {"id":mid,"ms":None} if mid else None

    def allowed(self, r):
        path = Path(r["rel"])
        return ((not self.kind_filter or self.kind_filter == r["kind"])
                and (not self.tag or self.tag in path.parts[:-1])
                and (not self.subfolder or path.is_relative_to(self.subfolder)))

    def valid_history(self, e):
        r = self.entries.get(e["id"])
        return (r and self.allowed(r) and e["id"] not in self.failed and (self.mode != "stars" or r["star"])
                and (self.mode != "marks" or any(m["id"] == e.get("mark") for m in self.marks)))

    def next(self):
        if not self.play_page():
            return
        self.remember()
        while self.cursor+1 < len(self.history):
            self.cursor += 1
            if self.valid_history(self.history[self.cursor]):
                self.display()
                return
        entry = self.draw()
        if not entry:
            self.empty()
            return
        self.history.append(entry)
        if len(self.history) > 1500:
            self.history.pop(0)
        self.cursor = len(self.history)-1
        self.display()

    def previous(self):
        if not self.play_page():
            return
        self.remember()
        for i in range(self.cursor-1,-1,-1):
            if self.valid_history(self.history[i]):
                self.cursor = i
                self.display()
                return
        self.notify("已经是第一条")

    def display(self, visit=None, pause_after=False):
        self.release_player()
        entry = self.history[self.cursor]
        self.current = entry["id"]
        r = self.entries[self.current]
        path = self.root / r["rel"]
        is_video = r["kind"] == "video"
        self.external = None
        self.pause_after = pause_after
        self.controls.hide()
        self.prev_btn.setEnabled(self.cursor > 0)
        self.flag.setEnabled(False)
        for w in (self.flag,self.timeline,self.play_btn,self.jump_btn,self.mute_btn,self.vol,self.pos,self.slash,self.end):
            w.setVisible(is_video)
        self.show_info()
        self.refresh_marks()
        if not path.is_file():
            self.problem("文件已移走或硬盘已断开")
            return
        if not is_video:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid() and max(size.width(),size.height()) > 4096:
                reader.setScaledSize(size.scaled(4096,4096,Qt.KeepAspectRatio))
            self.photo.picture = QPixmap.fromImage(reader.read())
            if self.photo.picture.isNull():
                self.problem("图片读取失败")
                return
            self.stage.setCurrentWidget(self.photo)
            self.photo.update()
        else:
            self.stage.setCurrentWidget(self.video)
            self.visit = visit or WatchVisit()
            saved = self.catalogue.db.execute("SELECT cover IS NOT NULL FROM watch WHERE media=?",
                                               (self.current,)).fetchone()
            self.need_cover = not saved or not saved[0]
            self.pos.setText("0:00")
            self.end.setText("0:00")
            self.timeline.duration = self.timeline.position = 0
            self.timeline.dragging = False
            self.timeline.update()
            player = self.player = QMediaPlayer(self)
            output = QAudioOutput(player)
            output.setVolume(self.audio.volume())
            output.setMuted(self.audio.isMuted())
            player.setAudioOutput(output)
            self.sink = QVideoSink(player)
            self.sink.videoFrameChanged.connect(self.frame_ready)
            player.setVideoSink(self.sink)
            self.pending = entry["ms"] if entry["ms"] is not None else -1
            player.mediaStatusChanged.connect(self.status_changed)
            player.durationChanged.connect(self.duration_changed)
            player.positionChanged.connect(self.position_changed)
            player.playbackStateChanged.connect(self.state_changed)
            player.errorOccurred.connect(self.player_error)
            player.setSource(QUrl.fromLocalFile(str(path)))
            player.play()
        self.place_overlay()

    def show_info(self):
        r = self.entries[self.current]
        self.name.setText(Path(r["rel"]).stem)
        self.name.setToolTip(r["rel"])
        self.star.setIcon(star_icon(False,bool(r["star"])))
        self.update_tags()

    def update_tags(self):
        if self.current in self.entries:
            fill_tags(self,Path(self.entries[self.current]["rel"]).parts[:-1])

    def mark_color(self, ms=None):
        if ms is None:
            ms = self.player.position() if self.player else 0
        active = any(abs(ms-pos)<=800 for pos in self.timeline.marks)
        if self.active_mark != active:
            self.flag.setIcon(star_icon(True,active))
            self.active_mark = active

    def frame_ready(self, frame):
        if self.sender() != self.sink or not frame.isValid():
            return
        self.video.present(frame)
        if self.pending is not None:
            return
        self.flag.setEnabled(True)
        if self.need_cover or self.thumbnail_pending:
            picture = self.frame_jpeg(frame)
            if picture:
                with self.catalogue.db:
                    if self.need_cover:
                        self.catalogue.db.execute("""
                            INSERT INTO watch(media,cover) VALUES(?,?)
                            ON CONFLICT(media) DO UPDATE SET cover=excluded.cover
                        """,(self.current,picture))
                        self.need_cover = False
                    for ms in self.thumbnail_pending:
                        self.catalogue.db.execute("UPDATE marks SET picture=? WHERE media=? AND ms=?",
                                                  (picture,self.current,ms))
                    self.thumbnail_pending.clear()
        if self.pause_after:
            self.pause_after = False
            self.player.pause()

    @staticmethod
    def frame_jpeg(frame):
        if not frame.isValid():
            return None
        image = frame.toImage()
        if image.isNull():
            return None
        preview = image.scaled(720,405,Qt.KeepAspectRatio,Qt.SmoothTransformation)
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.WriteOnly)
        return bytes(data) if preview.save(buf,"JPG",83) else None

    def duration_changed(self, duration):
        self.timeline.duration = duration
        self.end.setText(stamp(duration))
        self.timeline.update()
        self.apply_start()

    def status_changed(self, status):
        if not self.player or self.sender() != self.player:
            return
        if status in (QMediaPlayer.LoadedMedia,QMediaPlayer.BufferedMedia):
            self.apply_start()
        elif status == QMediaPlayer.EndOfMedia and not self.bad_timer.isActive():
            finished = self.player
            QTimer.singleShot(0, self, lambda: self.next() if self.player is finished else None)

    def apply_start(self):
        p = self.player
        if not p or self.pending is None or p.duration() <= 0 or not p.isSeekable():
            return
        target, self.pending = self.pending, None
        if target < 0:
            target = random_start(p.duration())
        target = min(target,p.duration()-1)
        self.history[self.cursor]["ms"] = target
        self.seek(target)

    def position_changed(self, ms):
        if self.player and self.pending is not None:
            self.apply_start()
        if self.visit and self.player and self.pending is None:
            if self.player.playbackState() == QMediaPlayer.PlayingState:
                self.visit.sample(ms)
                self.visit.persist(self.catalogue,self.current)
            else:
                self.visit.origin = None
        self.mark_color(ms)
        if not self.timeline.dragging:
            self.timeline.position = ms
            self.timeline.update()
            self.pos.setText(stamp(ms))

    def state_changed(self, state):
        self.play_btn.setIcon(icon("pause" if state == QMediaPlayer.PlayingState else "play"))
        if self.visit and self.player:
            if state == QMediaPlayer.PlayingState:
                self.visit.anchor(self.player.position())
            else:
                if self.visit.origin:
                    self.visit.sample(self.player.position())
                self.visit.origin = None
                self.visit.persist(self.catalogue,self.current,True)

    def player_error(self, err, text):
        if self.player and self.sender() == self.player and err != QMediaPlayer.NoError:
            self.problem("这个视频无法解码")

    def problem(self, reason):
        self.failed.add(self.current)
        self.release_player()
        self.notify(reason + "，正在切换下一条")
        self.bad_timer.start()

    def play_pause(self):
        if self.external:
            self.return_from_folder()
            return
        if self.player:
            if self.player.playbackState() == QMediaPlayer.PlayingState:
                self.player.pause()
            else:
                self.player.play()

    def seek(self, ms):
        if self.player:
            self.pending = None
            if self.visit:
                self.visit.anchor(ms)
            self.player.setPosition(ms)

    def reroll(self):
        if self.player and self.player.duration() > 0:
            self.seek(random_start(self.player.duration()))
            self.player.play()

    def favorite(self):
        if self.current in self.entries:
            self.catalogue.toggle_star(self.current)
            self.entries[self.current] = self.catalogue.db.execute(
                "SELECT id,rel,kind,star FROM media WHERE id=?",(self.current,)).fetchone()
            self.show_info()


    def bookmark(self):
        if not self.player or self.pending is not None or not self.player.duration():
            return
        ms = self.player.position()
        if any(abs(ms-pos)<=800 for pos in self.timeline.marks):
            return
        picture = self.frame_jpeg(self.video.frame)
        self.catalogue.mark(self.current,ms,picture)
        if not picture:
            self.thumbnail_pending.append(ms)
        self.refresh_marks()

    def collection_changed(self, row):
        mid = row["media"]
        if row["ms"] is None and mid in self.entries:
            self.entries[mid] = self.catalogue.db.execute(
                "SELECT id,rel,kind,star FROM media WHERE id=?",(mid,)).fetchone()
        elif row["ms"] is not None:
            self.refresh_marks()

    def mute_icon(self):
        self.mute_btn.setIcon(icon("volume-x" if self.audio.isMuted() else "volume-2"))

    def mute(self):
        self.audio.setMuted(not self.audio.isMuted())
        if self.player:
            self.player.audioOutput().setMuted(self.audio.isMuted())
        self.catalogue.save("mute",int(self.audio.isMuted()))
        self.mute_icon()

    def volume(self, value):
        self.audio.setVolume(value/100)
        if self.player:
            self.player.audioOutput().setVolume(value/100)
        if value and self.audio.isMuted():
            self.mute()
        self.catalogue.save("volume",value)

    def fullscreen(self):
        if not self.current and not self.isFullScreen():
            return
        entering = not self.isFullScreen()
        if entering:
            self.was_max = self.isMaximized()
            self.showFullScreen()
        elif self.was_max:
            self.showMaximized()
        else:
            self.showNormal()
        self.side.setVisible(not entering)
        self.full_btn.setIcon(icon("minimize" if entering else "maximize"))
        self.place_overlay()

    def place_overlay(self):
        height = 83 if self.current in self.entries and self.entries[self.current]["kind"] == "video" else 65
        self.controls.setGeometry(0,max(0,self.pane.height()-height),self.pane.width(),height)
        self.controls.raise_()

    def hover_controls(self, global_pos=None):
        if self.external and self.current in self.entries and self.root:
            path = self.root / self.entries[self.current]["rel"]
            if time.monotonic() >= self.external["check"]:
                self.external["check"] = time.monotonic()+.65
                if not path.is_file():
                    self.return_from_folder()
        if not self.play_page() or not self.current or QApplication.activeModalWidget():
            self.controls.hide()
            return
        point = self.pane.mapFromGlobal(global_pos if global_pos is not None else QCursor.pos())
        inside = self.pane.rect().contains(point)
        hovered = inside and point.y() >= self.pane.height()-self.controls.height()
        shown = hovered or self.timeline.dragging or self.vol.isSliderDown() or bool(QApplication.activePopupWidget())
        self.controls.setVisible(shown)
        if shown:
            self.controls.raise_()

    def open_location(self):
        if not self.play_page() or self.current not in self.entries or not self.root:
            return
        path = self.root / self.entries[self.current]["rel"]
        if not path.is_file():
            self.failed.add(self.current)
            self.next()
            return
        if not self.external:
            self.remember()
            paused = self.player and self.player.playbackState() != QMediaPlayer.PlayingState
            self.external = {"mid":self.current,"paused":bool(paused),"away":False,
                             "visit":self.visit, "check":time.monotonic()+.65}
            if self.player:
                self.photo.picture = QPixmap.fromImage(self.video.frame.toImage())
                self.stage.setCurrentWidget(self.photo)
                self.photo.update()
                self.release_player()
                self.play_btn.setIcon(icon("play"))
            mid = self.current
            QTimer.singleShot(0,self,lambda: self.launch_folder(mid,path))
        else:
            self.launch_folder(self.current,path)

    def launch_folder(self, mid, path):
        if not self.external or self.current != mid:
            return
        try:
            select_in_explorer(path)
        except OSError as exc:
            self.notify(str(exc))
            self.return_from_folder()

    def app_state(self, state):
        if self.external and not self.closing:
            if state != Qt.ApplicationActive:
                self.external["away"] = True
            elif self.external["away"]:
                self.return_from_folder()

    def return_from_folder(self):
        state,self.external = self.external,None
        if not state or self.current != state["mid"] or self.current not in self.entries:
            return
        if not self.root or not self.root.is_dir():
            self.open_library()
            return
        if not (self.root / self.entries[self.current]["rel"]).is_file():
            self.failed.add(self.current)
            self.next()
            self.rescan()
        elif self.entries[self.current]["kind"] == "video":
            self.display(visit=state["visit"],pause_after=state["paused"])

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Resize and obj is self.stage:
            self.place_overlay()
            if self.current in self.entries:
                QTimer.singleShot(0,self,self.update_tags)
            return False
        if kind not in (QEvent.MouseButtonPress,QEvent.MouseButtonRelease,QEvent.MouseMove,
                        QEvent.Wheel,QEvent.MouseButtonDblClick):
            return False
        if not self.current or QApplication.activeModalWidget():
            return False
        if kind == QEvent.MouseMove:
            self.hover_controls(event.globalPosition().toPoint())
        elif kind == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton:
            self.press = None
            self.fullscreen()
            return True
        elif kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self.press = event.globalPosition()
            return True
        elif kind == QEvent.MouseButtonRelease and self.press is not None:
            delta = event.globalPosition() - self.press
            self.press = None
            if abs(delta.x()) > 60 and abs(delta.x()) > abs(delta.y())*1.4:
                (self.next if delta.x() < 0 else self.previous)()
            elif self.external:
                self.return_from_folder()
            return True
        elif kind == QEvent.Wheel:
            d = event.angleDelta()
            axis = d.x() if abs(d.x()) > abs(d.y()) else d.y()
            if axis and time.monotonic()-self.last_wheel > .42:
                self.last_wheel = time.monotonic()
                (self.next if axis < 0 else self.previous)()
            return True
        return False

    def closeEvent(self, event):
        self.closing = True
        self.gallery.clear()
        self.hover_timer.stop()
        self.drive_timer.stop()
        self.refresh_timer.stop()
        self.external = None
        if self.worker:
            self.worker.set()
        self.release_player()
        for target in self.gesture_targets:
            target.removeEventFilter(self)
        self.catalogue.db.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Framepick")
    app.setApplicationDisplayName("拾帧 Framepick")
    app.setFont(QFont("Microsoft YaHei UI",10))
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE + PLAYER_STYLE)
    folder = Path(os.environ.get("FRAMEPICK_DATA") or
                  QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    folder.mkdir(parents=True,exist_ok=True)
    lock = QLockFile(str(folder / "framepick.lock"))
    if not lock.tryLock(0):
        QMessageBox.information(None,"拾帧","拾帧已在运行，请切换到已打开的窗口。")
        return 0
    w = Window(Catalogue(folder))
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
