// Machine translation. No native speaker has read it.
import type { appicon as en } from "../en/appicon";

export const appicon = {
  "appicon.nav": "アプリのアイコン",
  "appicon.title": "アプリのアイコン",
  "appicon.hint": "アプリのアイコンの色を選びます。すぐに反映され、再起動や更新の後もそのまま残ります。",
  "appicon.label": "アイコンの色",
  "appicon.default": "既定",
  "appicon.noteWindows": "ウィンドウ、タスクバーのボタン、インストーラーが作成したスタートメニューとデスクトップのショートカットがこの色になります。タスクバーにピン留めしたアイコンは変更されないため、アプリを開いている間も別の色で表示されることがあります。プログラムファイルは既定の色のままです。",
  "appicon.noteMac": "アプリを開いている間、Dock はこの色になります。Finder のアプリと、終了後に Dock に残るアイコンは既定の色のままです。",
  "appicon.saved": "反映しました。",
  "appicon.partly": "色は保存しましたが、一部を変更できませんでした：",
  "appicon.palette.blue-amber": "ブルーとアンバー",
  "appicon.palette.midnight-gold": "ミッドナイトブルーとゴールド",
  "appicon.palette.ink-green-gold": "深緑とゴールド",
  "appicon.palette.violet-pink": "バイオレットとピンク",
  "appicon.palette.coral-gold": "コーラルレッドとゴールド",
  "appicon.palette.graphite-orange": "グラファイトとオレンジ",
  "appicon.palette.sky-yellow": "スカイブルーとイエロー",
  "appicon.palette.white-blue": "ホワイトとブルー",
  "appicon.palette.wine-champagne": "ワインレッドとシャンパンゴールド",
  "notice.shell.icon.notSaved": "アイコンの色を保存できませんでした：{error}",
  "notice.shell.icon.notShown": "アプリのアイコンを変更できませんでした：{error}",
  "notice.shell.icon.shortcut": "ショートカット {path} のアイコンを変更できませんでした：{error}",
  "notice.shell.icon.shortcutUnread": "ショートカット {path} を読み取れないため、アイコンはそのままです：{error}",
} satisfies Record<keyof typeof en, string>;
