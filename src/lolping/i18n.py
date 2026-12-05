"""Small runtime English/Chinese dictionary for user-facing DeepPing text.

The default is English.  Chinese is intentionally a display-time translation:
sector names, config keys and file paths stay in their original form so the
existing configuration and DSH contract do not change.
"""

from __future__ import annotations

from PyQt5.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QWidget,
)

LANGUAGES: dict[str, str] = {"en": "English", "zh": "中文"}
_CURRENT = "en"

_ZH: dict[str, str] = {
    # window / groups
    "DeepPing settings": "DeepPing 设置",
    "Preview": "预览",
    "Trigger": "触发",
    "Wheel": "轮盘",
    "Slices": "扇区",
    "Ping feedback": "Ping 反馈",
    "System": "系统",
    # labels
    "Live preview — Apply to use it on the desktop": "实时预览 — 应用后生效",
    "Hold:": "按住：",
    "Mouse button:": "鼠标键：",
    "Appearance:": "外观：",
    "Screenshot size:": "截图尺寸：",
    "Mark duration:": "标记时长：",
    "Volume:": "音量：",
    "Ping wheel enabled": "启用轮盘",
    "Pause hotkey:": "暂停热键：",
    "Capture cache folder:": "截图缓存目录：",
    "Current cache:": "当前缓存：",
    "Include window context:": "包含窗口上下文：",
    "Agent screenshot offset limit:": "Agent 截图偏移上限：",
    "Dual View:": "Dual View：",
    "DSH follow-up prompt:": "DSH 跟进提示词：",
    "Per-sector prompts (blank = default):": "分扇区提示词（留空 = 默认）：",
    "uses default": "使用默认",
    "Reserve the trigger for DeepPing": "为 DeepPing 保留触发键",
    "Click without dragging sends a basic ping": "未拖动单击发送基础 ping",
    "Show labels": "显示标签",
    "Show icons": "显示图标",
    "Enable sounds": "启用音效",
    "Hover ticks": "悬停音",
    "Start with Windows": "开机启动",
    "Open settings when DeepPing starts": "启动 DeepPing 时打开设置",
    "DSH mode (only injected slices selectable)": "DSH 模式（仅可选中已注入扇区）",
    "Allow agent tools (local bridge)": "允许 Agent 工具（本地桥）",
    "Night mode for this window": "此窗口夜间模式",
    "Reset to defaults": "恢复默认",
    "Apply": "应用",
    "Close": "关闭",
    "Browse…": "浏览…",
    "Reset prompt": "重置提示词",
    "Edit…": "编辑…",
    "Use default": "使用默认",
    "Cancel": "取消",
    "Save": "保存",
    # combo values
    "Off": "关",
    "On": "开",
    "Off (default)": "关闭（默认）",
    "Auto (only when the focus crop is uninformative)": "自动（仅在聚焦图无信息时）",
    "Auto (only when the crop is uninformative)": "自动（仅在聚焦图无信息时）",
    "Always (focus + window/screen)": "总是（聚焦 + 窗口/全屏）",
    "App only": "仅应用",
    "App + window title": "应用 + 窗口标题",
    "Full": "完整",
    "Jarvis": "Jarvis",
    # tray
    "Settings…": "设置…",
    "Pause": "暂停",
    "Resume": "继续",
    "Ping history log": "Ping 历史日志",
    "Open config folder": "打开配置目录",
    "Open latency log": "打开延迟日志",
    "Quit": "退出",
    "Language": "语言",
    "Language:": "语言：",
    "English": "English",
    "中文": "中文",
    # notifications / capture selector
    "Running.": "运行中。",
    "Pings paused.": "已暂停 Ping。",
    "Pings enabled.": "Ping 已启用。",
    "Keyboard/mouse capture stopped and is being restarted.": "键鼠捕获已停止，正在重启。",
    "Screenshot copied — press Ctrl+V in the image-search tab.": "截图已复制 — 在图片搜索标签页按 Ctrl+V。",
    "Global keyboard/mouse capture could not start. The wheel will not open. See the log for details.": "无法启动全局键鼠捕获，轮盘不会打开。详情见日志。",
    "DEEP PING // AREA CAPTURE": "DEEP PING // 截图区域",
    "DRAG  ·  RESIZE": "拖动  ·  缩放",
    "CAPTURE": "确认",
    "CANCEL": "取消",
    "ENTER": "回车",
    "ESC": "Esc",
    "NEW SESSION": "新会话",
    "CURRENT SESSION": "当前会话",
    'Radius:': '半径：',
    'Dead zone:': '死区：',
    'Icon size:': '图标大小：',
    'Jarvis backdrop:': 'Jarvis 底板：',
    'Fade-in speed:': '淡入速度：',
    'Choose capture area for Enemy Missing': '为 Enemy Missing 选择截图区域',
    'Choose capture area for On My Way': '为 On My Way 选择截图区域',
    'Reselect capture area after Danger release': 'Danger 释放后重新选择',
    'Paste captures into the image search automatically': '自动把截图粘贴到图片搜索',
    'Left button': '左键',
    'Right button': '右键',
    'Middle button': '中键',
    'Side button 1 (X1)': '侧键 1（X1）',
    'Side button 2 (X2)': '侧键 2（X2）',
    'Full — bounds + id (advanced)': '完整 — 边界 + 窗口 ID（高级）',
    'Applied': '已应用',
    'On: the wheel can be triggered. Off: it cannot.': '开：可以触发挥盘。关：不能触发。',
    'A press and release without moving places the centre ping. Turn this off if a click should always cancel the wheel instead.': '不移动的按下并松开会发送中心 ping。关闭后，点击只用于取消轮盘。',
    'Clicks released inside the dead zone cancel the ping.': '在死区内松开鼠标会取消 ping。',
    'The v0.4.0 look is fixed; there is no theme selector.': 'v0.4.0 的外观是固定的，没有主题选择器。',
    'Draw a vector icon (or your own image) on every slice.': '在每个扇区绘制矢量图标（或自定义图片）。',
    'Opacity of the dark plate behind the jarvis rings (0-100 %).': 'Jarvis 圆环后深色底板的透明度（0–100%）。',
    'Screenshot size used by both Enemy Missing and On My Way.\nThe frame shows it while a slice is hovered for 0.5 s.': 'Enemy Missing 和 On My Way 共用的截图尺寸。\n悬停扇区 0.5 秒时显示对应范围。',
    'After choosing Enemy Missing, drag/resize a capture frame and press\nEnter to capture. Off uses the fixed 640x360 crop.': '选择 Enemy Missing 后可拖动/缩放截图框，按 Enter 截图。\n关闭时使用固定 640×360 裁剪。',
    'After choosing On My Way, drag/resize the area used for OCR and\nimage search. Off uses the fixed centre crop.': '选择 On My Way 后可拖动/缩放 OCR 与图片搜索区域。\n关闭时使用固定中心裁剪。',
    'Play a short tick when the highlighted slice changes.': '高亮扇区变化时播放短促提示音。',
    'Folder for new capture/search/context PNGs. Leave blank for the\ndefault app-data folder. Existing files are not moved.': '新的截图/搜索/上下文 PNG 保存目录。留空使用默认应用数据目录。\n已有文件不会自动移动。',
    'Slices without an injected function are dimmed and cannot be selected.\nInjected: Enemy Missing (region capture intent), On My Way (web search).\nWithout DeepSeek Harness this option is saved but inactive.': '未注入功能的扇区会变暗且不可选。\n已注入：Enemy Missing（区域截图）、On My Way（网页搜索）。\n没有 DeepSeek Harness 时该选项只保存、不生效。',
    'DeepPing works without DeepSeek Harness; the DSH integration is optional.': 'DeepPing 无需 DeepSeek Harness 也可运行，DSH 集成是可选的。',
    'How far (0-400 px) the agent may shift a fresh screenshot from the ping point.': 'Agent 新截图相对 ping 点的最大偏移（0–400 px）。',
    'Adds a second image: the target window, or the screen when there is no\nwindow. Auto only adds it when the focus crop is near-blank.': '附加第二张图：目标窗口；没有窗口时附整屏。\n自动模式仅在聚焦图接近空白时附加。',
    'Window titles can contain file names, URLs or account names.\nOff sends only the screenshot; Full adds bounds and the window id.': '窗口标题可能包含文件名、URL 或账号名。\n关闭时只发截图；完整模式附加边界和窗口 ID。',
    'On My Way copies the screenshot and opens the image-search tab; this\nsends Ctrl+V once the browser is in front. Turn it off to paste by hand.': 'On My Way 会复制截图并打开图片搜索标签页；此选项在浏览器到前台后发送 Ctrl+V。\n关闭后需手动粘贴。',
    'Text sent with an Enemy Missing screenshot. {label} becomes the ping\nname. Leave blank to use the default. Applies to new pings only.': 'Enemy Missing 截图时发送的文本。{label} 会替换为 ping 名称。\n留空使用默认值；仅对新 ping 生效。',
    'Restore the built-in follow-up prompt.': '恢复内置跟进提示词。',
    "Edit this sector's follow-up prompt.": '编辑此扇区的跟进提示词。',
    "Remove this sector's override.": '移除此扇区的覆盖设置。',
}

# Strings used with .format() keep their placeholders in the dictionary source.
_ZH.update(
    {
        "Running. {hint}": "运行中。{hint}",
    }
)


def set_language(code: str) -> None:
    global _CURRENT
    _CURRENT = "zh" if str(code).lower().startswith("zh") else "en"


def language() -> str:
    return _CURRENT


def tr(text: str) -> str:
    if _CURRENT == "en":
        return text
    if text.startswith("DeepSeek Harness not detected"):
        return (
            "未检测到 DeepSeek Harness - DSH 模式会保存但不生效；普通轮盘仍可用。"
        )
    if text.startswith("DeepSeek Harness detected. Optional plugin"):
        return (
            "检测到 DeepSeek Harness。可选插件 lolping-intents 未安装；"
            "Enemy Missing 截图会保留在本地。"
        )
    if text.startswith("DeepSeek Harness detected. Plugin") and "older" in text:
        return text.replace("DeepSeek Harness detected.", "检测到 DeepSeek Harness。")\
            .replace("is older than", "低于").replace(
                "update it to enable the automatic follow-up.",
                "请更新插件以启用自动跟进。",
            )
    if text.startswith("DeepSeek Harness detected. Plugin") and text.endswith(" ready."):
        return text.replace("DeepSeek Harness detected.", "检测到 DeepSeek Harness。")\
            .replace("ready.", "已就绪。")
    return _ZH.get(text, text)


def _remember(widget, attr: str, source: str) -> None:
    widget.setProperty(f"_i18n_{attr}", source)


def _source(widget, attr: str, current: str) -> str:
    return str(widget.property(f"_i18n_{attr}") or current)


def _translate_combo(combo: QComboBox) -> None:
    source = combo.property("_i18n_items")
    if not isinstance(source, list) or len(source) != combo.count():
        source = [combo.itemText(i) for i in range(combo.count())]
        combo.setProperty("_i18n_items", list(source))
    for index, text in enumerate(source):
        combo.setItemText(index, tr(str(text)))


def apply_language(root: QWidget | None) -> None:
    """Translate an already-built widget tree, preserving English originals."""
    if root is None:
        return
    widgets = [root, *root.findChildren(QWidget)]
    for widget in widgets:
        try:
            if isinstance(widget, QGroupBox):
                current = widget.title()
                source = _source(widget, "title", current)
                _remember(widget, "title", source)
                widget.setTitle(tr(source))
            if hasattr(widget, "text") and isinstance(widget, (QLabel, QAbstractButton)):
                current = widget.text()
                source = _source(widget, "text", current)
                _remember(widget, "text", source)
                widget.setText(tr(source))
            if isinstance(widget, QLineEdit):
                current = widget.placeholderText()
                if current:
                    source = _source(widget, "placeholder", current)
                    _remember(widget, "placeholder", source)
                    widget.setPlaceholderText(tr(source))
            if isinstance(widget, QComboBox):
                _translate_combo(widget)
            if hasattr(widget, "windowTitle"):
                current = widget.windowTitle()
                if current:
                    source = _source(widget, "windowTitle", current)
                    _remember(widget, "windowTitle", source)
                    widget.setWindowTitle(tr(source))
            tooltip = widget.toolTip()
            if tooltip:
                source = _source(widget, "tooltip", tooltip)
                _remember(widget, "tooltip", source)
                widget.setToolTip(tr(source))
        except (RuntimeError, AttributeError):
            continue
