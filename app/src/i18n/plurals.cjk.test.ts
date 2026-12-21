import { describe, expect, it } from "vitest";
import { type PluralBase, plural } from ".";
import { CATALOGS } from "./catalog";

type Locale = "zh-CN" | "ja";
type Pin = Readonly<Record<Locale, string>>;

const ARGS = { langs: "X", size: "1 GB", notInstalled: "X", percent: 50, filesDone: 0, done: "1 MB", total: "2 MB", target: "F:/x", parts: "X", name: "X" };

/** Every plural at a count of 1, read by a person. The Record type makes tsc fail when a plural key has no pin. */
const AT_ONE: Record<PluralBase, Pin> = {
  "redoRange.lines": { "zh-CN": "这一段里有 1 行字幕会被替换。", ja: "この部分の字幕 1 行が置き換えられます。" },
  "redoRange.count": { "zh-CN": "1 行字幕", ja: "1 行" },
  "redoRange.failed": {
    "zh-CN": "有 1 行新字幕无法翻译成X。播放器会照常标出翻译失败，可以在那里让模型重新翻译。",
    ja: "新しい字幕 1 行をXに翻訳できませんでした。プレーヤーでいつもの翻訳失敗の印が付くので、そこでモデルに翻訳し直させられます。",
  },
  "redoRange.edits": { "zh-CN": "这一段里有 1 行你手动修改过的字幕，会被替换。", ja: "この部分には手動で修正した字幕が 1 行あり、置き換えられます。" },
  "hw.missingTitle": { "zh-CN": "还缺 1 项，共 1 GB：", ja: "1 件が不足しています（合計 1 GB）：" },
  "hw.optionMissing": { "zh-CN": "缺少 1 项，要下载 1 GB", ja: "1 件が不足、1 GB のダウンロードが必要です" },
  "download.retries": { "zh-CN": "重试 1 次", ja: "1 回再試行" },
  "models.summary": {
    "zh-CN": "已安装 1 项，共 1 GB。模型和可执行文件需另外下载，可以在这里删除、校验、修复或重新下载。",
    ja: "1 件をインストール済み、合計 1 GB。モデルと実行ファイルはアプリとは別にダウンロードされます。ここで削除、検証、修復、再ダウンロードができます。",
  },
  "storage.confirm.body": {
    "zh-CN": "原文件夹中目前有 1 个已安装的模型（1 GB）。如果只更改文件夹，模型会留在原处，本软件在新文件夹中会显示为“X”。",
    ja: "元のフォルダーにインストール済みのモデルが 1 件（1 GB）あります。フォルダーだけを変更すると、モデルは元の場所に残り、新しいフォルダーではアプリに「X」と表示されます。",
  },
  "storage.moving": { "zh-CN": "移动中 50%：0 / 1 个文件，1 MB / 2 MB", ja: "移動中 50%：0 / 1 ファイル、1 MB / 2 MB" },
  "storage.moved": { "zh-CN": "移动完成：1 个文件（1 GB）已移到 F:/x", ja: "移動が完了しました：1 ファイル（1 GB）を F:/x に移動しました" },
  "edits.kept": { "zh-CN": "重新翻译后已保留 1 条手动修改", ja: "再翻訳後も手動の修正を 1 件保持しました" },
  "edits.unmatched": {
    "zh-CN": "1 条修改因原文已变而没有应用，仍保存在项目文件夹的 edits 文件中",
    ja: "原文が変わったため、修正 1 件は適用されませんでした。プロジェクトフォルダーの edits ファイルには残っています",
  },
  "batch.clearKept": {
    "zh-CN": "有 1 个已完成的项目先留在队列里：视频还没能加入播放列表，软件下次启动时会再试一次。",
    ja: "完了した 1 件はキューに残ります。動画をまだプレイリストに追加できていません。アプリは次回の起動時にもう一度試みます。",
  },
  "queue.added": { "zh-CN": "已将 1 项加入队列", ja: "1 件をバッチに追加しました" },
  "playlist.count": { "zh-CN": "1 个视频", ja: "動画 1 本" },
  "retranslate.changed": { "zh-CN": "1 条已重新翻译", ja: "1 件を再翻訳しました" },
  "retranslate.same": { "zh-CN": "1 条模型给出的译文和原来相同", ja: "1 件はモデルの翻訳が元と同じでした" },
  "retranslate.kept": { "zh-CN": "1 条模型的回答没有通过检查，保持原样", ja: "1 件はモデルの回答がチェックに通らなかったため、元のままです" },
  "retranslate.notDone": { "zh-CN": "1 条还没翻译，因为模型停止响应了", ja: "1 件はモデルが応答しなくなったため、翻訳されていません" },
  "libraryDelete.lost.edits": { "zh-CN": "你手动修改过的 1 句字幕", ja: "手動で修正した 1 行" },
  "libraryDelete.lost.backupEdits": { "zh-CN": "备份里你手动修改过的 1 句字幕", ja: "バックアップ内の手動で修正した 1 行" },
  "libraryDelete.lost.setAside": { "zh-CN": "本软件另外移开保存的 1 个损坏文件", ja: "このアプリが別に保管した破損ファイル 1 件" },
  "libraryDelete.lost.batch": { "zh-CN": "队列里这个视频已结束的 1 个项目", ja: "バッチにあるこの動画の終了した項目 1 件" },
  "batch.countdown.sleepAfter": { "zh-CN": "秒后进入睡眠。", ja: "秒後にスリープします。" },
  "batch.countdown.shutdownAfter": { "zh-CN": "秒后关机。", ja: "秒後にシャットダウンします。" },
  "player.foot.edited": { "zh-CN": "已修改 1 条，重新翻译时会保留", ja: "1 件を編集済み。再翻訳しても保持されます" },
  "player.failedNote": {
    "zh-CN": "1 条字幕翻译失败：X。原因是模型多次给出的回答都没有通过检查，例如夹杂日文、字数不符。",
    ja: "1 件の字幕の翻訳に失敗しました：X。モデルの回答が何度もチェックに通らなかったためです（例：日本語が混ざる、文字数が合わない）。",
  },
  "player.failedNoteZh": {
    "zh-CN": "1 条字幕翻译失败：X。原因是模型多次给出的回答都没有通过检查，例如夹杂中文、字数不符。",
    ja: "1 件の字幕の翻訳に失敗しました：X。モデルの回答が何度もチェックに通らなかったためです（例：中国語が混ざる、文字数が合わない）。",
  },
  "terms.conflict.intro": { "zh-CN": "有 1 个词在已启用的表里译法不同。请选择要用的译名。", ja: "オンにしたリストの間で、1 語の訳が異なります。使う訳語を選んでください。" },
  "terms.count": { "zh-CN": "1 个词", ja: "1 語" },
  "terms.fix.fixed": { "zh-CN": "已修正 1 句，并保存为你自己的编辑。", ja: "1 行を修正しました。自分の編集として保存されます。" },
  "terms.fix.offered": { "zh-CN": "有 1 句只是建议，按“应用”才会修改。", ja: "1 行は提案だけです。「適用」を押すまで変わりません。" },
  "terms.fix.looked": { "zh-CN": "已检查 1 句。", ja: "1 行を確認しました。" },
  "terms.fix.unchecked": { "zh-CN": "有 1 句无法检查，保持原样。", ja: "1 行は確認できず、そのままです。" },
  "terms.imported": { "zh-CN": "已导入“X”，共 1 个词。", ja: "「X」をインポートしました（1 語）。" },
  "terms.more": { "zh-CN": "再显示 1 行", ja: "さらに 1 行を表示" },
  "terms.pick.on": { "zh-CN": "启用 1 个", ja: "1 件オン" },
};

describe("zh-TW plurals", () => {
  const catalog = CATALOGS["zh-TW"] as Readonly<Record<string, string>>;

  it.each(Object.keys(AT_ONE))("%s.one says the same as .other, since .one is never shown", (base) => {
    expect(new Intl.PluralRules("zh-TW").select(1)).toBe("other");
    expect(catalog[`${base}.one`]).toBe(catalog[`${base}.other`]);
  });
});

const say = plural as (locale: Locale, base: PluralBase, n: number, args: typeof ARGS) => string;
const LOCALES: readonly Locale[] = ["zh-CN", "ja"];

describe.each(LOCALES)("%s plurals", (locale) => {
  it("has no plural forms, so the .other text is what a count of 1 shows", () => {
    const rules = new Intl.PluralRules(locale);
    expect([0, 1, 2, 21].map((n) => rules.select(n))).toEqual(["other", "other", "other", "other"]);
  });

  for (const [base, pin] of Object.entries(AT_ONE) as [PluralBase, Pin][]) {
    it(`${base} reads right for one`, () => {
      expect(say(locale, base, 1, ARGS)).toBe(pin[locale]);
    });

    it(`${base}.one says the same as .other, since .one is never shown`, () => {
      const catalog = CATALOGS[locale] as Readonly<Record<string, string>>;
      expect(catalog[`${base}.one`]).toBe(catalog[`${base}.other`]);
    });
  }
});
