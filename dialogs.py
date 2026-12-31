from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QSlider, QVBoxLayout

from widgets import button, label, row


class Settings(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("媒体库设置")
        self.setMinimumWidth(450)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 23)
        layout.setSpacing(14)
        layout.addWidget(label("媒体库设置", "section"))
        layout.addWidget(label("媒体文件夹"))
        lib = window.lib
        path = label(lib["path"] if lib else "尚未选择", "muted")
        path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path.setWordWrap(True)
        layout.addWidget(path)
        actions = row()
        select = button("选择文件夹", "folder-open", "chip")
        select.clicked.connect(lambda: self.done(2))
        refresh = button("重新扫描", "refresh-cw", "chip")
        refresh.setEnabled(bool(lib))
        refresh.clicked.connect(lambda: self.done(3))
        actions.addWidget(select)
        actions.addWidget(refresh)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addSpacing(9)
        layout.addWidget(label("混合浏览时的视频比例"))
        mix = row()
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0,100)
        slider.setValue(window.ratio)
        value = label(f"{slider.value()}%", "time")
        value.setMinimumWidth(43)
        def adjust(percent):
            window.ratio = percent
            window.catalogue.save("ratio", percent)
            value.setText(f"{percent}%")
        slider.valueChanged.connect(adjust)
        mix.addWidget(slider,1)
        mix.addWidget(value)
        layout.addLayout(mix)
        note = label("每次打开自动检查新增文件。收藏和时间点保存在这台电脑上。", "muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        end = row()
        end.addStretch()
        close = button("完成", style="primary")
        close.clicked.connect(self.accept)
        end.addWidget(close)
        layout.addLayout(end)
