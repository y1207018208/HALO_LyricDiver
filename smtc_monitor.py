# -*- coding: utf-8 -*-
"""
Windows SMTC (系统媒体会话) 监听:
获取当前播放媒体 (网易云音乐桌面端/网页版均支持) 的标题/歌手/进度/播放状态。
"""
import asyncio
import logging

from winsdk.windows.media.control import \
    GlobalSystemMediaTransportControlsSessionManager as MediaManager
from winsdk.windows.media.control import \
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus

log = logging.getLogger('smtc')


class SMTCSession:
    """当前媒体会话的快照"""

    def __init__(self):
        self.title = ''
        self.artist = ''
        self.album = ''
        self.position = 0.0       # 秒
        self.total = 0.0
        self.start_time = 0.0     # 媒体时间线起点 (Unix 时间戳, 用于检测拖动进度条)
        self.is_playing = False
        self.source = ''          # 来源应用
        self.song_id = None       # 歌曲 ID (InfLink-rs 插件通过 Genre 字段上报 NCM-{id})

    def describe(self):
        return '%s - %s' % (self.title, self.artist)


class SMTCManager:
    """SMTC 管理器: 跟踪当前会话的标题/歌手/进度/播放状态"""

    def __init__(self, on_song_change=None, on_playback_change=None, poll_interval=0.25):
        self.manager = None
        self.session = None
        self.on_song_change = on_song_change
        self.on_playback_change = on_playback_change
        self.poll_interval = poll_interval
        self._running = False
        self._song_key = None

    async def start(self):
        self.manager = await MediaManager.request_async()
        self._running = True
        asyncio.ensure_future(self._poll_loop())

    def stop(self):
        self._running = False

    async def _poll_loop(self):
        while self._running:
            try:
                await self._poll_once()
            except Exception as e:
                log.debug('poll error: %s', e)
            await asyncio.sleep(self.poll_interval)

    async def _poll_once(self):
        if not self.manager:
            return
        try:
            sess = self.manager.get_current_session()
        except Exception:
            sess = None
        if sess is None:
            if self.session is not None:
                self.session = None
                if self.on_song_change:
                    self.on_song_change(None)
            return
        if self.session is None:
            self.session = sess
            self._song_key = None

        # 会话切换了
        try:
            info = await sess.try_get_media_properties_async()
        except Exception:
            info = None
        title = info.title or '' if info else ''
        artist = info.artist or '' if info else ''
        album = info.album_title or '' if info else ''
        song_id = None
        try:
            for g in (info.genres or []):
                if str(g).startswith('NCM-'):
                    song_id = str(g)[4:]
                    break
        except Exception:
            pass
        try:
            source = sess.source_app_user_model_id or ''
        except Exception:
            source = ''
        # 播放状态与进度
        try:
            status = sess.get_playback_info().playback_status
        except Exception:
            status = None
        try:
            tl = sess.get_timeline_properties()
            position = tl.position.total_seconds() if tl else 0.0
            total = tl.end_time.total_seconds() if tl else 0.0
            start_time = tl.start_time.timestamp() if tl and tl.start_time else 0.0
        except Exception:
            position, total, start_time = 0.0, 0.0, 0.0
        is_playing = status == PlaybackStatus.PLAYING

        new_key = (title, artist, album, source)
        if new_key != self._song_key:
            # 只在"正在播放"时切换歌曲: 排除已关闭应用残留的暂停会话;
            # 未播放时先不记录, 等真正开始播放再触发
            if is_playing and title and self._source_ok(source):
                self._song_key = new_key
                if self.on_song_change:
                    self.on_song_change(self._snapshot(title, artist, album, position, total, is_playing, start_time, song_id))
        if self.on_playback_change:
            self.on_playback_change(self._snapshot(title, artist, album, position, total, is_playing, start_time, song_id))

    @staticmethod
    def _source_ok(source):
        """只接受网易云客户端与浏览器 (网页版); 排除哔哩哔哩等视频应用"""
        s = source.lower()
        for key in ('netease', 'cloudmusic', '163.com'):
            if key in s:
                return True
        for browser in ('chrome', 'msedge', 'firefox', 'opera', 'brave'):
            if browser in s:
                return True
        log.debug('忽略媒体来源: %s', source)
        return False

    def _snapshot(self, title, artist, album, position, total, is_playing, start_time=0.0, song_id=None):
        s = SMTCSession()
        s.title, s.artist, s.album = title, artist, album
        s.position, s.total = position, total
        s.start_time = start_time
        s.is_playing = is_playing
        s.song_id = song_id
        return s
