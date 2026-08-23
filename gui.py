# -*- coding: utf-8 -*-
"""图形控制面板 (PyQt6): 模式互斥 + 自定义文字 + 预设/颜色/场景 + 托盘后台运行"""
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QLabel, QPushButton,
                             QVBoxLayout, QHBoxLayout, QGridLayout, QFrame, QLineEdit,
                             QSystemTrayIcon, QMenu)
from PyQt6.QtCore import Qt, pyqtSignal, QObject
from PyQt6.QtGui import QFont, QIcon, QPixmap, QColor, QAction

import presets


class Bridge(QObject):
    """驱动线程 -> UI 线程的状态桥"""
    status_changed = pyqtSignal(str)
    song_changed = pyqtSignal(str)


def _make_tray_icon():
    pm = QPixmap(32, 32)
    pm.fill(QColor(100, 160, 255))
    return QIcon(pm)


class ControlPanel(QMainWindow):
    def __init__(self, driver):
        super().__init__()
        self.driver = driver
        self.bridge = Bridge()
        self.bridge.status_changed.connect(self._on_status)
        self.bridge.song_changed.connect(self._on_song)
        self._quit_requested = False
        self._build_ui()
        self._build_tray()
        # 驱动回调 -> 桥信号
        driver.ui_status = self.bridge.status_changed.emit
        driver.ui_song = self.bridge.song_changed.emit

    # ---------- UI ----------
    def _build_ui(self):
        self.setWindowTitle('网易云歌词驱动')
        self.setFixedWidth(580)
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setSpacing(8)

        # 模式选择 (互斥: 歌词同步 / 文字 / 场景)
        mrow = QHBoxLayout()
        self.btn_lyric = QPushButton('🎵 歌词同步')
        self.btn_lyric.setCheckable(True)
        self.btn_lyric.setChecked(True)
        self.btn_lyric.clicked.connect(lambda: self._set_mode('lyric'))
        mrow.addWidget(self.btn_lyric)
        self.btn_text = QPushButton('📝 文字')
        self.btn_text.setCheckable(True)
        self.btn_text.clicked.connect(lambda: self._set_mode('text'))
        mrow.addWidget(self.btn_text)
        self.btn_scene = QPushButton('🎬 场景')
        self.btn_scene.setCheckable(True)
        self.btn_scene.clicked.connect(lambda: self._set_mode('scene'))
        mrow.addWidget(self.btn_scene)
        self.lbl_song = QLabel('歌曲: —')
        self.lbl_song.setFont(QFont('Microsoft YaHei', 9, QFont.Weight.Bold))
        mrow.addWidget(self.lbl_song, 1)
        root.addLayout(mrow)
        self.lbl_status = QLabel('状态: 等待音乐…')
        root.addWidget(self.lbl_status)
        root.addWidget(self._hline())

        # 自定义文字输入
        root.addWidget(self._section('自定义文字 (输入后回车或点发送)'))
        trow = QHBoxLayout()
        self.edit_text = QLineEdit()
        self.edit_text.setPlaceholderText('输入想显示的文字…')
        self.edit_text.returnPressed.connect(self._send_custom_text)
        trow.addWidget(self.edit_text, 1)
        btn_send = QPushButton('发送')
        btn_send.clicked.connect(self._send_custom_text)
        trow.addWidget(btn_send)
        root.addLayout(trow)
        root.addWidget(self._hline())

        # 文字预设
        root.addWidget(self._section('文字预设'))
        grid = QGridLayout()
        for i, text in enumerate(presets.TEXT_PRESETS):
            btn = QPushButton(text)
            btn.clicked.connect(lambda _, t=text: self._apply_preset(t))
            grid.addWidget(btn, i // 5, i % 5)
        root.addLayout(grid)
        root.addWidget(self._hline())

        # 颜色
        root.addWidget(self._section('颜色'))
        crow = QHBoxLayout()
        for name, rgb in presets.COLORS.items():
            btn = QPushButton(name)
            btn.setStyleSheet('background-color: rgb(%d,%d,%d); color: %s;'
                              % (rgb[0], rgb[1], rgb[2],
                                 'black' if sum(rgb) > 400 else 'white'))
            btn.clicked.connect(lambda _, r=rgb, n=name: self._apply_color(n, r))
            crow.addWidget(btn)
        root.addLayout(crow)
        root.addWidget(self._hline())

        # 场景
        root.addWidget(self._section('场景'))
        srow = QHBoxLayout()
        for key, label in presets.SCENES.items():
            btn = QPushButton(label)
            btn.clicked.connect(lambda _, k=key: self._apply_scene(k))
            srow.addWidget(btn)
        root.addLayout(srow)
        root.addWidget(self._hline())

        # 底部
        brow = QHBoxLayout()
        self.btn_top = QPushButton('置顶显示')
        self.btn_top.setCheckable(True)
        self.btn_top.clicked.connect(self._toggle_top)
        brow.addWidget(self.btn_top)
        self.btn_inflink = QPushButton('安装 InfLink-rs (精准进度)')
        self.btn_inflink.clicked.connect(self._install_inflink)
        brow.addWidget(self.btn_inflink)
        brow.addStretch()
        root.addLayout(brow)
        lbl_tip = QLabel('关闭窗口 = 后台运行 (托盘可退出)')
        lbl_tip.setStyleSheet('color: gray;')
        root.addWidget(lbl_tip)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(_make_tray_icon(), self)
        self.tray.setToolTip('网易云歌词驱动')
        menu = QMenu()
        act_show = QAction('显示面板', self)
        act_show.triggered.connect(self._show_panel)
        menu.addAction(act_show)
        act_quit = QAction('退出', self)
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self._show_panel()
            if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    def _show_panel(self):
        self.showNormal()
        self.activateWindow()

    def _quit(self):
        self._quit_requested = True
        self.tray.hide()
        QApplication.instance().quit()

    def closeEvent(self, event):
        if self._quit_requested:
            event.accept()
            return
        # 关闭窗口 = 最小化到托盘后台运行
        self.hide()
        self.tray.showMessage('网易云歌词驱动', '已在后台运行, 点击托盘图标可重新打开面板')
        event.ignore()

    def _section(self, text):
        lbl = QLabel(text)
        lbl.setFont(QFont('Microsoft YaHei', 9, QFont.Weight.Bold))
        return lbl

    def _hline(self):
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        return line

    # ---------- 动作 ----------
    def _set_mode(self, mode):
        """模式互斥切换: lyric / text / scene"""
        self.driver.mode = mode
        self.driver.log_mode(mode)
        self.btn_lyric.setChecked(mode == 'lyric')
        self.btn_text.setChecked(mode == 'text')
        self.btn_scene.setChecked(mode == 'scene')
        if mode == 'lyric':
            self.lbl_status.setText('模式: 歌词同步 (自动跟随播放)')
        elif mode == 'text':
            self.lbl_status.setText('模式: 文字 (选择预设或输入自定义文字)')
        else:
            self.lbl_status.setText('模式: 场景 (选择设备内置场景)')

    def _send_custom_text(self):
        text = self.edit_text.text().strip()
        if not text:
            return
        self._set_mode('text')
        if self.driver.ensure_device():
            self.driver.pixelbar.set_layout(self.driver.lyric_layout(), self.driver.current_color)
            if self.driver.pixelbar.send_text(text):
                self.driver.last_text_shown = text
                self.lbl_status.setText('已显示: %s' % text)

    def _apply_preset(self, text):
        self._set_mode('text')
        if self.driver.ensure_device():
            self.driver.pixelbar.set_layout(self.driver.lyric_layout(), self.driver.current_color)
            if self.driver.pixelbar.send_text(text):
                self.driver.last_text_shown = text
                self.lbl_status.setText('已显示预设: %s' % text)

    def _apply_color(self, name, rgb):
        self.driver.current_color = rgb
        if self.driver.ensure_device():
            # 主题颜色命令 (0xEF 03): 设备所有显示的颜色来源
            self.driver.pixelbar.set_theme_color(rgb)
            self.driver.pixelbar.set_layout(self.driver.lyric_layout(), rgb)
            if self.driver.last_text_shown:
                self.driver.pixelbar.send_text_force(self.driver.last_text_shown)
            self.lbl_status.setText('颜色: %s %s' % (name, rgb))

    def _apply_scene(self, key):
        self._set_mode('scene')
        if self.driver.ensure_device():
            if self.driver.pixelbar.set_scene(key, self.driver.current_color):
                self.driver.last_text_shown = None
                self.lbl_status.setText('场景: %s' % presets.SCENES[key])

    def _toggle_top(self, checked):
        flags = self.windowFlags()
        if checked:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()

    # ---------- InfLink-rs 安装 ----------
    def _install_inflink(self):
        self.btn_inflink.setEnabled(False)
        self.lbl_status.setText('正在下载 InfLink-rs 插件…')

        def work():
            import os
            import shutil
            import subprocess
            import urllib.request
            import tempfile
            try:
                tmp = tempfile.mkdtemp(prefix='inflink_')
                plugin_path = os.path.join(tmp, 'InfLink-rs.plugin')
                installer_path = os.path.join(tmp, 'betterncm_installer.exe')
                urllib.request.urlretrieve(
                    'https://github.com/apoint123/inflink-rs/releases/download/v3.2.11/InfLink-rs.plugin',
                    plugin_path)
                self.bridge.status_changed.emit('正在下载 BetterNCM 安装器…')
                urllib.request.urlretrieve(
                    'https://github.com/std-microblock/BetterNCM-Installer/releases/download/1.2.0/betterncm_installer.exe',
                    installer_path)
                # 复制插件到 BetterNCM 插件目录 (Roaming 为主, Local 兜底)
                for base in (os.environ.get('APPDATA', ''), os.environ.get('LOCALAPPDATA', '')):
                    plugins_dir = os.path.join(base, 'BetterNCM', 'plugins')
                    os.makedirs(plugins_dir, exist_ok=True)
                    shutil.copy2(plugin_path, plugins_dir)
                # 启动 BetterNCM 安装器
                os.startfile(installer_path)  # noqa
                self.bridge.status_changed.emit('插件已就位。请在安装器中完成安装, 然后完全退出并重启网易云音乐')
            except Exception as e:
                self.bridge.status_changed.emit('安装失败: %s' % e)
            finally:
                self.btn_inflink.setEnabled(True)

        import threading
        threading.Thread(target=work, daemon=True).start()

    # ---------- 驱动状态回调 (来自驱动线程) ----------
    def _on_status(self, text):
        self.lbl_status.setText(text)

    def _on_song(self, text):
        self.lbl_song.setText(text)


def run_gui(driver):
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)   # 关闭窗口不退出, 托盘常驻后台
    win = ControlPanel(driver)
    win.show()
    return app, win
