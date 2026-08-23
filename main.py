# -*- coding: utf-8 -*-
"""
网易云音乐歌词实时显示驱动 — 漫步者花再 Halo PixelBar (深渊字幕音箱)

工作原理 (协议逆向自官方 TempoHub + 社区验证实现):
  1. 通过 Windows SMTC 媒体会话获取网易云音乐当前播放的 歌名/歌手/进度;
  2. 通过网易云公共 API 搜索歌曲并获取 LRC 歌词, 解析为时间轴;
  3. 按播放进度定位当前歌词行, 通过 USB HID 发送到音箱字幕屏。

依赖: pip install hidapi winsdk requests PyQt6
运行: python main.py  (图形面板模式; --console 为命令行模式)
"""
import asyncio
import logging
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pixelbar_hid import PixelBar
from smtc_monitor import SMTCManager
import netease_lyrics
import presets


def _setup_logging():
    handlers = []
    # 日志写入文件 (窗口模式下无控制台)
    log_dir = os.path.join(os.environ.get('LOCALAPPDATA', '.'), 'NetEaseLyricDriver')
    os.makedirs(log_dir, exist_ok=True)
    fh = logging.FileHandler(os.path.join(log_dir, 'driver.log'), encoding='utf-8')
    fh.setFormatter(logging.Formatter('%(asctime)s [%(name)s] %(message)s'))
    handlers.append(fh)
    try:
        if sys.stdout and hasattr(sys.stdout, 'fileno') and sys.stdout.fileno() > 0:
            sh = logging.StreamHandler()
            sh.setFormatter(logging.Formatter('%(asctime)s [%(name)s] %(message)s'))
            handlers.append(sh)
    except Exception:
        pass
    logging.basicConfig(level=logging.INFO, handlers=handlers)
    return logging.getLogger('driver')


log = _setup_logging()

# 歌词显示布局 (0xEF 命令): 可选 left/center/right/stretch/scroll_ltr/scroll_rtl
LYRIC_LAYOUT = 'center'
# 歌词文字颜色 (RGB, 0-255)
LYRIC_COLOR = (255, 255, 255)
# 待机文字: 音乐停止/播放器关闭后屏幕显示的内容 (留空 = 保持最后显示不变)
IDLE_TEXT = ''
# 退出/关闭歌词同步后显示的设备场景 (clock/game/work/read/cats/dogs/memes/cyber/waves)
IDLE_SCENE = 'clock'


class LyricDriver:
    def __init__(self):
        self.pixelbar = PixelBar()
        self.current = None          # 当前歌曲信息 {'title','artist','timeline'}
        self.last_line = None
        # 进度跟踪:
        # 优先用 SMTC 报告的进度 (网页版会更新); 网易云桌面端不报告进度 (恒为 0),
        # 此时回退到本地时钟: 从歌曲开始播放起用单调时钟累积。
        self.pos_accum = 0.0         # 累积进度 (秒)
        self.pos_stamp = None        # 播放中: 最近一次开始计时的时间点
        self.is_playing = False
        self.device_connected = False
        self.current_color = LYRIC_COLOR
        self.mode = 'lyric'                  # 显示模式: lyric(歌词同步) / text(文字) / scene(场景) — 互斥
        self.last_text_shown = None          # 当前屏幕文字 (换色时重绘用)
        self.skip_until = 0.0                # 进度跳变后抑制发送的截止时间 (防逐句追词)
        self.ui_status = lambda text: None   # GUI 状态回调 (由面板设置)
        self.ui_song = lambda text: None     # GUI 歌曲回调 (由面板设置)

    def lyric_layout(self):
        return LYRIC_LAYOUT

    def idle_scene(self):
        """退出/关闭歌词同步后显示的设备场景"""
        return IDLE_SCENE

    def log_mode(self, mode):
        log.info('模式切换: %s', {'lyric': '歌词同步', 'text': '文字', 'scene': '场景'}.get(mode, mode))

    # ---------- 设备 ----------
    def try_connect_device(self):
        if self.pixelbar.is_open():
            return True
        ok = self.pixelbar.open()
        if ok:
            log.info('PixelBar 已连接')
            self.pixelbar.set_layout(LYRIC_LAYOUT)
            self.device_connected = True
        else:
            log.info('未找到 PixelBar, 10 秒后重试')
        return ok

    def ensure_device(self):
        if self.pixelbar.is_open():
            return True
        return self.try_connect_device()

    # ---------- 歌词 ----------
    def on_song_change(self, snap):
        if snap is None:
            # 音乐停止/播放器关闭: 恢复待机界面
            self.current = None
            self.last_line = None
            if IDLE_TEXT and self.ensure_device():
                self.pixelbar.send_text(IDLE_TEXT)
                log.info('待机: 显示 "%s"', IDLE_TEXT)
            return
        title, artist = snap.title, snap.artist
        if not title:
            self.current = None
            return
        key = (title, artist)
        if self.current and self.current.get('key') == key:
            return
        log.info('歌曲切换: %s - %s, 拉取歌词...', title, artist)
        self.ui_song('歌曲: %s - %s' % (title, artist))
        self.current = {'key': key, 'title': title, 'artist': artist, 'timeline': None}
        self.last_line = None
        # 每首歌重新确认布局与颜色 (防止官方软件覆盖后不恢复)
        if self.mode == 'lyric' and self.ensure_device():
            self.pixelbar.set_layout(LYRIC_LAYOUT, self.current_color)
            # 先显示歌名, 歌词到位后自动切换为歌词
            song_title = ('%s - %s' % (title, artist)) if artist else title
            if self.pixelbar.send_text(song_title):
                self.last_text_shown = song_title
        # 新歌: 进度从 SMTC 报告的进度开始 (0 则从本地时钟计时)
        self.pos_accum = snap.position if snap.position > 0 else 0.0
        self.pos_stamp = time.monotonic() if snap.is_playing else None
        timeline = None
        if snap.song_id:
            # InfLink-rs 上报了歌曲 ID: 按 ID 直接取词 (版本绝对准确)
            timeline = netease_lyrics.fetch_lyric_by_id(snap.song_id)
            if timeline:
                log.info('歌词已获取 (InfLink ID %s, %d 行)', snap.song_id, len(timeline))
            else:
                log.info('ID %s 无歌词, 回退搜索', snap.song_id)
        if timeline is None:
            timeline = netease_lyrics.fetch_lyric_timeline(title, artist, snap.total)
        if timeline:
            self.current['timeline'] = timeline
            log.info('歌词已获取 (%d 行)', len(timeline))
        else:
            log.info('未找到歌词 (纯音乐或未收录), 屏幕保持显示歌名')
            self.current['timeline'] = None

    def on_playback(self, snap):
        if snap is None:
            return
        was_playing = self.is_playing
        self.is_playing = snap.is_playing
        if snap.is_playing != was_playing:
            self.ui_status('状态: %s' % ('播放中' if snap.is_playing else '已暂停'))
        if snap.position > 0:
            # SMTC 报告了真实进度: 直接锚定 (网页版等)
            if abs(snap.position - self.current_position()) > 1.5:
                # 进度大幅跳变 (拖动进度条): 抑制 1.5 秒发送, 一步跳到当前行
                self.skip_until = time.monotonic() + 1.5
                log.info('进度跳变 %.0fs -> %.0fs, 抑制逐句追词', self.current_position(), snap.position)
            self.pos_accum = snap.position
            self.pos_stamp = time.monotonic() if snap.is_playing else None
        elif snap.is_playing and not was_playing:
            # 恢复播放 (桌面端不报进度): 从冻结点继续计时
            self.pos_stamp = time.monotonic()
        elif not snap.is_playing and was_playing:
            # 暂停: 冻结累积进度
            self.pos_accum = self.current_position()
            self.pos_stamp = None

    def current_position(self):
        if self.is_playing and self.pos_stamp is not None:
            return self.pos_accum + (time.monotonic() - self.pos_stamp)
        return self.pos_accum

    # ---------- 主循环 ----------
    async def run(self):
        self.try_connect_device()
        smtc = SMTCManager(on_song_change=self.on_song_change,
                           on_playback_change=self.on_playback)
        await smtc.start()
        log.info('歌词驱动已启动')
        device_retry = 0
        while True:
            await asyncio.sleep(0.25)
            # 设备重连
            device_retry += 1
            if not self.pixelbar.is_open():
                if device_retry % 40 == 0:      # 每 10 秒
                    self.try_connect_device()
            # 歌词同步 (模式互斥: 仅 lyric 模式推送)
            cur = self.current
            if self.mode != 'lyric' or not cur or not cur.get('timeline'):
                continue
            if time.monotonic() < self.skip_until:
                continue
            line = netease_lyrics.find_current_lyric(cur['timeline'], self.current_position())
            if line and line != self.last_line:
                if self.ensure_device():
                    if self.pixelbar.send_text(line):
                        self.last_line = line
                        self.last_text_shown = line
                        log.info('→ %s', line)
                    else:
                        log.warning('发送失败')


def _cleanup(driver):
    """退出清理: 切回时钟场景, 避免屏幕继续滚动最后一句歌词"""
    try:
        if driver.pixelbar.is_open():
            driver.pixelbar.set_scene(IDLE_SCENE, driver.current_color)
    except Exception:
        pass
    driver.pixelbar.close()


def _run_driver_thread(driver):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(driver.run())
    except KeyboardInterrupt:
        pass
    finally:
        _cleanup(driver)


def main():
    driver = LyricDriver()
    if '--console' in sys.argv:
        # 命令行模式 (调试用)
        try:
            asyncio.run(driver.run())
        except KeyboardInterrupt:
            log.info('退出')
        finally:
            _cleanup(driver)
        return
    # 图形面板模式 (无控制台窗口, 关闭面板 = 托盘后台运行)
    import gui
    threading.Thread(target=_run_driver_thread, args=(driver,), daemon=True).start()
    app, win = gui.run_gui(driver)
    app.exec()
    _cleanup(driver)


if __name__ == '__main__':
    main()
