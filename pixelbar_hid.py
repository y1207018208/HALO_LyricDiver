# -*- coding: utf-8 -*-
"""
Halo PixelBar (漫步者花再深渊字幕音箱) HID 屏幕文字协议
协议来源: 社区已验证的开源实现 (HaloPixelToolBox / halo-pixelbar-mcp, 2026-07 真机验证):

发送帧 (HID 接口 4, usage_page=0xFF14, 64 字节输出报告):
    [0x2E, 0xAA, 0xED, cmd, len_hi, len_lo] + payload + [checksum] + 0 填充
    checksum = 帧内第 2 字节 (0xAA) 起求和 & 0xFF

响应帧: [0x2F, 0xBB, 0xEC, cmd, len_hi, len_lo, payload, checksum, ...]

命令:
    0xE7  文字查询    payload [0]
    0xE8  文字设置    payload [0, utf8长度, utf8字节...]  (≤16字符/48字节)
    0xEE  屏幕状态查询
    0xEF  屏幕设置    (布局/场景/主题颜色)
    0x66/0x67 硬件音量查询/设置
"""
import hid as hidapi

VID = 0x2D99
PID = 0xA106

SYNC = 0x2E
HEADER = 0xAA
DEVICE_TYPE = 0xED
SYNC_RESP = 0x2F
HEADER_RESP = 0xBB

CMD_TEXT_QUERY = 0xE7
CMD_TEXT_SET = 0xE8
CMD_SCREEN_QUERY = 0xEE
CMD_SCREEN_SET = 0xEF
CMD_VOLUME_QUERY = 0x66
CMD_VOLUME_SET = 0x67

PACKET_LENGTH = 64
MAX_TEXT_CHARS = 16
MAX_TEXT_BYTES = 48

# 屏幕文字布局 (0xEF): [0x01, R, G, B, 0x00, 0x02, scroll, mode, 0xFF]
LAYOUTS = {
    'left': (0, 0), 'center': (0, 1), 'right': (0, 2), 'stretch': (0, 3),
    'scroll_ltr': (1, 0), 'scroll_rtl': (1, 1),
}

SCENE_IDS = {'clock': 0, 'game': 1, 'work': 2, 'read': 3, 'cats': 4,
             'dogs': 5, 'memes': 6, 'cyber': 7, 'waves': 8}


def _pad(data):
    packet = bytes(data)
    if len(packet) > PACKET_LENGTH:
        raise ValueError('packet too long: %d' % len(packet))
    return packet + bytes(PACKET_LENGTH - len(packet))


def build_packet(cmd, payload):
    body = bytes(payload)
    packet = bytearray([SYNC, HEADER, DEVICE_TYPE, cmd,
                        (len(body) >> 8) & 0xFF, len(body) & 0xFF])
    packet.extend(body)
    packet.append(sum(packet[1:]) & 0xFF)
    return _pad(packet)


def build_text_packet(text):
    """文字设置帧 (0xE8): [0, utf8长度, utf8字节...]"""
    text = text.strip()[:MAX_TEXT_CHARS]
    data = text.encode('utf-8')
    if len(data) > MAX_TEXT_BYTES:
        while len(data) > MAX_TEXT_BYTES:
            text = text[:-1]
            data = text.encode('utf-8')
    return build_packet(CMD_TEXT_SET, [0x00, len(data)] + list(data))


def build_layout_packet(layout='center', rgb=(255, 255, 255)):
    """屏幕文字布局帧 (0xEF)"""
    scroll, mode = LAYOUTS[layout]
    return build_packet(CMD_SCREEN_SET, [0x01, rgb[0], rgb[1], rgb[2], 0x00, 0x02, scroll, mode, 0xFF])


def build_scene_packet(scene, rgb=(255, 255, 255), template=0):
    """设备内置场景帧 (0xEF)"""
    sid = SCENE_IDS.get(scene, 0)
    if scene == 'clock':
        return build_packet(CMD_SCREEN_SET, [0x01, rgb[0], rgb[1], rgb[2], 0x00, 0x01, 0x00, 0x00, 0xFF])
    return build_packet(CMD_SCREEN_SET, [0x02, rgb[0], rgb[1], rgb[2], 0x00, 0x01, sid, template, 0xFF])


def build_theme_color_packet(rgb):
    """主题颜色帧 (0xEF): [03 R G B 00 00 FF FF FF] — 设备全部显示的实际颜色来源"""
    return build_packet(CMD_SCREEN_SET, [0x03, rgb[0], rgb[1], rgb[2], 0x00, 0x00, 0xFF, 0xFF, 0xFF])


class PixelBar:
    """Halo PixelBar 控制 (屏幕文字/布局/场景/主题色)"""

    def __init__(self):
        self.dev = None

    @staticmethod
    def find_interfaces():
        return [d for d in hidapi.enumerate(VID, PID)
                if d.get('interface_number') == 4 and d.get('usage_page') == 0xFF14]

    def open(self):
        for d in self.find_interfaces():
            try:
                self.dev = hidapi.device()
                self.dev.open_path(d['path'])
                return True
            except Exception:
                self.dev = None
        return False

    def close(self):
        if self.dev:
            try:
                self.dev.close()
            except Exception:
                pass
            self.dev = None

    def is_open(self):
        return self.dev is not None

    def send_text(self, text):
        """发送一行文字到字幕屏 (0xE8)"""
        return self._write(build_text_packet(text))

    def send_text_full(self, text, source_id=0x00, package_max=55):
        """多包发送完整文字 (官方 __send 逻辑): 每包 [源ID, 总字节数] + 文本块,
        设备按总长度自动拼合 — 支持超过 16 字/48 字节的长文本"""
        data = list(text.encode('utf-8'))
        total = len(data)
        if total == 0:
            return True
        ok = True
        for i in range(0, len(data), package_max):
            chunk = data[i:i + package_max]
            payload = [source_id, total] + chunk
            if not self._write(build_packet(CMD_TEXT_SET, payload)):
                ok = False
        return ok

    def send_text_force(self, text):
        """强制重绘: 截到 15 字再附加零宽字符 (16 字上限内), 绕过设备的相同文字去重"""
        return self._write(build_text_packet(text[:15] + '​'))

    def set_layout(self, layout='center', rgb=(255, 255, 255)):
        """设置文字显示布局 (0xEF)"""
        return self._write(build_layout_packet(layout, rgb))

    def set_scene(self, scene, rgb=(255, 255, 255), template=0):
        """切换到设备内置场景 (0xEF)"""
        return self._write(build_scene_packet(scene, rgb, template))

    def set_theme_color(self, rgb):
        """设置主题颜色 (0xEF 03 命令) — 设备显示的真正颜色"""
        return self._write(build_theme_color_packet(rgb))

    def _write(self, packet):
        if not self.dev:
            return False
        try:
            return self.dev.write(packet) >= 0
        except Exception:
            return False


if __name__ == '__main__':
    pb = PixelBar()
    if pb.open():
        print('device open')
        pb.set_layout('center')
        pb.send_text('你好 PixelBar 歌词测试')
        pb.close()
    else:
        print('device not found')
