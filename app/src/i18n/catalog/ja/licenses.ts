// Machine translation. No native speaker has read it.
import type { licenses as en } from "../en/licenses";

export const licenses = {
  "lic.title": "サードパーティのライセンス",
  "lic.hint": "アプリが別途ダウンロードする各モデルと実行ファイルのライセンスと入手元です。リンクはブラウザーで開きます。",
  "lic.program.pre": "このプログラムのライセンスは ",
  "lic.program.post": " です。ソースコード：",
  "lic.ffmpeg.a": "インストーラーには FFmpeg 8.1（",
  "lic.ffmpeg.b": " ビルド、GPL および nonfree コンポーネントは含まない）が同梱されています。独立した ffmpeg.exe と DLL としてインストールフォルダーの ffmpeg サブフォルダーに置かれ、ご自身で置き換えられます。FFmpeg のソースコード：",
  "lic.ffmpeg.c": "、ビルドスクリプト：",
  "lic.ffmpeg.d": "。完全な表記は、インストールフォルダーの THIRD_PARTY.md にあります。",
  "lic.ffmpegMac.a": "このアプリには FFmpeg は含まれません。Homebrew でインストールしたものを使い、ライセンスはそのコピーに付属するものに従います。詳しくは ",
  "lic.ffmpegMac.b": "。",
  "lic.ffmpegInApp.a": "このアプリには FFmpeg 8.1（",
  "lic.ffmpegInApp.b": " ビルド、GPL および nonfree のコンポーネントなし）が、独立した ffmpeg と ffprobe のプログラムとして同梱されています。字幕の焼き込みにも使います。FFmpeg のソース：",
  "lic.ffmpegLinux.b": " ビルド、GPL および nonfree のコンポーネントなし）が、独立した ffmpeg と ffprobe のプログラムとその共有ライブラリとして、アプリ内（ffmpeg フォルダーと lib フォルダー）に同梱されています。字幕の焼き込みにも使います。FFmpeg のソース：",
  "lic.ffmpegInApp.c": "。ビルド方法、含まれるライブラリとそのライセンスは、アプリ内（Contents/Resources）の THIRD_PARTY.md と ffmpeg フォルダーにあります。",
  "lic.ffmpegLinux.d": "。完全な表記は、アプリ内の THIRD_PARTY.md にあります（.deb でインストールした場合は /usr/lib/Yimu）。",
  "lic.name": "名前",
  "lic.version": "バージョン",
  "lic.license": "ライセンス",
  "lic.links": "リンク",
  "lic.fullText": "ライセンス全文",
  "lic.source": "ダウンロード元",
} satisfies Record<keyof typeof en, string>;
