# 网易云歌词驱动 · NetEase Lyric Driver

> 在 Windows 上用网易云音乐播放歌曲时，把歌词实时显示到 **漫步者花再 Halo PixelBar（深渊字幕音箱）** 的字幕屏上。
> 官方 TempoHub 只支持 QQ 音乐，本驱动补充网易云支持。

![Windows](https://img.shields.io/badge/Windows-10+-blue) ![Python](https://img.shields.io/badge/Python-3.9%2B-green)

---

## 工作原理

协议逆向自官方 TempoHub + 社区验证实现：

1. **获取播放状态** — 通过 Windows SMTC 媒体会话获取网易云当前播放的 歌名 / 歌手 / 进度；
2. **获取歌词** — 通过网易云公共 API（无需登录）搜索歌曲并获取 LRC 歌词，解析为时间轴；
3. **发送字幕** — 按播放进度定位当前歌词行，通过 USB HID 发送到音箱字幕屏。

## 快速开始

```bash
# 1. 安装依赖（Windows 10+，Python 3.9+）
pip install -r requirements.txt

# 2. 运行（图形面板模式）
python main.py

# 命令行模式（无图形界面）
python main.py --console
```

### 使用步骤

1. USB 连接音箱；
2. 双击桌面 `NetEaseLyricDriver.exe`（或运行 `python main.py`）；
3. 在网易云音乐（桌面客户端或网页版均可）播放歌曲；
4. 歌词自动显示，切歌时先显示歌名再切换歌词。

> 💾 已打包的 exe 可在 **Releases** 页面下载，无需安装 Python。

## 面板功能

- 🎵 **歌词同步 / 📝 文字 / 🎬 场景** — 三个互斥模式，点哪个就停留在哪个，不会互相覆盖；
- **自定义文字输入框** — 任意文字发送到屏幕；
- **文字预设** — 全力营业中、生日快乐等 10 个（可改 `presets.py` 增删）；
- **颜色** — 8 种预设色，点击立即换色（主题色命令）；
- **场景** — 时钟 / 游戏 / 赛博 / 喵星人等 9 个设备内置场景；
- **置顶显示** — 面板置顶；
- **安装 InfLink-rs** — 精准进度插件（见「已知限制」）。

### 后台运行

关闭面板窗口 = 最小化到系统托盘继续后台运行。

- 托盘图标：单击恢复面板，右键菜单可退出；
- 退出时自动切回时钟场景，不会残留滚动歌词。

### 日志

运行日志保存在 `%LOCALAPPDATA%\NetEaseLyricDriver\driver.log`。

## 已知限制

1. **拖动进度条后歌词会重新计时（有偏移）**
   网易云 3.x 更换了架构，BetterNCM / InfLink-rs 插件暂无法注入，系统拿不到真实进度。等 BetterNCM 适配 3.x 后，点面板的「安装 InfLink-rs」即可修复；或降级网易云到 2.10.x 使用。
2. **歌词行超过 16 字会被截断**（设备显示上限）。
3. **与官方 TempoHub 同时运行会互相覆盖屏幕**，建议听歌词时关闭 TempoHub。

## 项目结构

```
├── main.py              # 驱动主程序（布局 / 颜色 / 待机配置在顶部）
├── gui.py               # 图形面板（含 InfLink-rs 安装）
├── pixelbar_hid.py      # HID 协议（帧格式、命令）
├── netease_lyrics.py    # 网易云歌词 API 与解析
├── smtc_monitor.py      # Windows 媒体会话监听
├── presets.py           # 预设 / 场景 / 颜色目录
├── requirements.txt     # 运行依赖
└── 使用说明.txt          # 完整使用文档
```

## 重新打包 exe

```bash
python -m pip install pyinstaller
pyinstaller --onefile --noconsole --windowed \
  --name NetEaseLyricDriver --distpath dist --workpath build --specpath build main.py
```

## 免责声明

本项目仅供学习研究使用，数据来自网易云公共接口。请遵守相关法律法规及网易云音乐服务条款。
