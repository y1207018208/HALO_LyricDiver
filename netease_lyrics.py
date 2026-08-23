# -*- coding: utf-8 -*-
"""
网易云音乐歌词获取 (直连公共 API, 无需登录)
流程: 按歌名+歌手搜索 -> 评分选歌 -> 获取 LRC -> 解析时间轴
"""
import re

import requests

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://music.163.com/',
}
TIMEOUT = 8


def search_song(title, artist, limit=20):
    """按歌名(+歌手)搜索 (cloudsearch/pc), 返回歌曲列表"""
    songs = []
    queries = []
    if title:
        queries.append('%s %s' % (title, artist) if artist else title)
    for q in queries:
        if not q.strip():
            continue
        try:
            r = requests.post('https://music.163.com/api/cloudsearch/pc',
                              data={'s': q, 'type': 1, 'limit': limit, 'offset': 0, 'total': 'true'},
                              headers=HEADERS, timeout=TIMEOUT)
            data = r.json()
        except Exception:
            continue
        for s in (data.get('result') or {}).get('songs') or []:
            songs.append({
                'id': s.get('id'),
                'name': s.get('name', ''),
                'artists': '/'.join(a.get('name', '') for a in s.get('ar') or s.get('artists') or []),
                'album': (s.get('al') or s.get('album') or {}).get('name', ''),
                'duration': (s.get('dt') or s.get('duration') or 0) // 1000,
            })
        if songs:
            break
    return songs


def _score(song, title, artist, duration=None):
    def norm(s):
        s = re.sub(r'[\(\[（【].*?[\)\]）】]', '', s or '')
        return re.sub(r'[\s\-—_·,，.。!！?？\'"“”]', '', s).lower()

    nt, na = norm(title), norm(artist)
    ns, nr = norm(song['name']), norm(song['artists'])
    if not nt or not ns:
        return 0
    score = 0
    if ns == nt and (not na or nr == na or na in nr or nr in na):
        score = 100
    elif ns == nt:
        score = 80
    elif ns.startswith(nt) or nt.startswith(ns):
        score = 60
    elif nt in ns or ns in nt:
        score = 50
    if score and na:
        if nr == na:
            score += 10
        elif na in nr or nr in na:
            score += 5
    # 时长匹配: 差异 ≤5 秒满分, 5% 内加分, 超过 15% 大幅扣分 (排除翻唱)
    if duration and song.get('duration'):
        diff = abs(song['duration'] - duration)
        if diff <= 5:
            score += 20
        elif diff <= max(10, duration * 0.05):
            score += 10
        elif diff > duration * 0.15:
            score -= 40
    return score


def get_lyric_lrc(song_id):
    try:
        r = requests.get('https://music.163.com/api/song/lyric',
                         params={'id': song_id, 'lv': -1, 'kv': -1, 'tv': -1},
                         headers=HEADERS, timeout=TIMEOUT)
        data = r.json()
    except Exception:
        return None
    lrc = data.get('lrc') or {}
    return lrc.get('lyric') or None


def parse_lrc_to_timeline(lrc_text):
    """解析 LRC -> [(time_sec, line_text), ...]"""
    timeline = []
    for line in (lrc_text or '').splitlines():
        tags = re.findall(r'\[(\d{1,2}):(\d{1,2})(?:[.:](\d{1,3}))?\]', line)
        text = re.sub(r'\[\d{1,2}:\d{1,2}(?:[.:]\d{1,3})?\]', '', line).strip()
        if not tags or not text:
            continue
        if text.startswith(('作词', '作曲', '编曲', '制作人', '混音', '母带', '和声',
                            '演唱', '歌手', '吉他', '贝斯', '鼓', '键盘', '录音',
                            '监制', '出品', '发行', '词', '曲')):
            continue
        for mm, ss, frac in tags:
            ms = int(frac.ljust(3, '0')) if frac else 0
            timeline.append((int(mm) * 60 + int(ss) + ms / 1000.0, text))
    timeline.sort(key=lambda x: x[0])
    return timeline


def find_current_lyric(timeline, current_seconds):
    """按播放进度定位当前歌词行"""
    if not timeline:
        return None
    result = None
    for time_sec, lyric_text in timeline:
        if time_sec <= current_seconds:
            result = lyric_text
        else:
            break
    return result


def fetch_lyric_by_id(song_id):
    """按歌曲 ID 直接获取歌词 (InfLink-rs 上报 ID 时使用, 版本绝对准确)"""
    try:
        song_id = int(song_id)
    except (TypeError, ValueError):
        return None
    lrc = get_lyric_lrc(song_id)
    return parse_lrc_to_timeline(lrc) or None


def fetch_lyric_timeline(title, artist, duration=None):
    """搜索 -> 按评分排序 -> 逐个试歌词 (跳过无词候选) -> 解析; 失败返回 None"""
    songs = search_song(title, artist)
    songs.sort(key=lambda s: _score(s, title, artist, duration), reverse=True)
    best = None
    for song in songs[:5]:
        lrc = get_lyric_lrc(song['id'])
        timeline = parse_lrc_to_timeline(lrc)
        if not timeline:
            continue
        if duration and duration > 0 and timeline[-1][0] > 0:
            span = timeline[-1][0]
            # 歌词时间轴总长与歌曲时长偏差过大 = 版本不匹配 (翻唱/演唱会版等), 换下一个候选
            if abs(span - duration) > max(12, duration * 0.12):
                if best is None:
                    best = timeline
                continue
        return timeline
    return best
