// Machine translation. No native speaker has read it.
import type { appicon as en } from "../en/appicon";

export const appicon = {
  "appicon.nav": "软件图标",
  "appicon.title": "软件图标",
  "appicon.hint": "选择本软件图标的颜色。选择后立即生效，重新启动或更新后保持不变。",
  "appicon.label": "图标颜色",
  "appicon.default": "默认",
  "appicon.noteWindows": "窗口、任务栏按钮，以及安装程序创建的“开始”菜单快捷方式和桌面快捷方式使用这个颜色。你固定到任务栏的图标不会跟着改，即使本软件开着，也可能显示别的颜色。程序文件本身保持默认颜色。",
  "appicon.noteMac": "本软件打开时，程序坞显示这个颜色。访达中的本软件，以及软件关闭后留在程序坞的图标，保持默认颜色。",
  "appicon.saved": "已应用。",
  "appicon.partly": "颜色已保存，但有些地方没有改成：",
  "appicon.palette.blue-amber": "蓝色与琥珀色",
  "appicon.palette.midnight-gold": "午夜蓝与金色",
  "appicon.palette.ink-green-gold": "墨绿与金色",
  "appicon.palette.violet-pink": "紫色与粉色",
  "appicon.palette.coral-gold": "珊瑚红与金色",
  "appicon.palette.graphite-orange": "石墨灰与橙色",
  "appicon.palette.sky-yellow": "天蓝与黄色",
  "appicon.palette.white-blue": "白色与蓝色",
  "appicon.palette.wine-champagne": "酒红与香槟金",
  "notice.shell.icon.notSaved": "无法保存图标颜色：{error}",
  "notice.shell.icon.notShown": "无法更换软件图标：{error}",
  "notice.shell.icon.shortcut": "无法更换快捷方式 {path} 的图标：{error}",
  "notice.shell.icon.shortcutUnread": "无法读取快捷方式 {path}，图标保持原样：{error}",
} satisfies Record<keyof typeof en, string>;
