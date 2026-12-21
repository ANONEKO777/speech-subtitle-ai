import { describe, expect, it } from "vitest";
import { type PluralBase, plural } from ".";

type Pin = { readonly args: Readonly<Record<string, string | number>>; readonly one: string; readonly other: string };

/** Every English plural, at 1 and at 2. The Record type makes tsc fail when a plural key has no pin. */
const PINS: Record<PluralBase, Pin> = {
  "hw.missingTitle": { args: { size: "1 GB" }, one: "1 item still missing, 1 GB in total:", other: "2 items still missing, 1 GB in total:" },
  "hw.optionMissing": { args: { size: "1 GB" }, one: "1 item missing, 1 GB to download", other: "2 items missing, 1 GB to download" },
  "download.retries": { args: {}, one: "Retried 1 time", other: "Retried 2 times" },
  "models.summary": {
    args: { size: "1 GB" },
    one: "1 item installed, 1 GB in total. Models and runtimes are downloaded separately from the app. You can delete, verify, repair or download them again here.",
    other: "2 items installed, 1 GB in total. Models and runtimes are downloaded separately from the app. You can delete, verify, repair or download them again here.",
  },
  "storage.confirm.body": {
    args: { size: "1 GB", notInstalled: "Not installed" },
    one: "1 installed model (1 GB) is in the old folder. If you only change the folder, it stays where it is, and the app will show it as “Not installed” in the new folder.",
    other: "2 installed models (1 GB) are in the old folder. If you only change the folder, they stay where they are, and the app will show them as “Not installed” in the new folder.",
  },
  "storage.moving": {
    args: { percent: 50, filesDone: 0, done: "1 MB", total: "2 MB" },
    one: "Moving 50%: 0 / 1 file, 1 MB / 2 MB",
    other: "Moving 50%: 0 / 2 files, 1 MB / 2 MB",
  },
  "storage.moved": {
    args: { size: "2 MB", target: "F:/x" },
    one: "Move complete: 1 file (2 MB) moved to F:/x",
    other: "Move complete: 2 files (2 MB) moved to F:/x",
  },
  "edits.kept": { args: {}, one: "Kept 1 manual edit after re-translating", other: "Kept 2 manual edits after re-translating" },
  "edits.unmatched": {
    args: {},
    one: "1 edit was not applied because its source text changed, and it is still in the edits file in the project folder",
    other: "2 edits were not applied because their source text changed, and they are still in the edits file in the project folder",
  },
  "batch.clearKept": {
    args: {},
    one: "1 finished item stays in the queue: its video could not be added to its playlist yet. The app tries again at the next start.",
    other: "2 finished items stay in the queue: their videos could not be added to their playlists yet. The app tries again at the next start.",
  },
  "queue.added": { args: {}, one: "1 item added to the batch", other: "2 items added to the batch" },
  "playlist.count": { args: {}, one: "1 video", other: "2 videos" },
  "libraryDelete.lost.edits": { args: {}, one: "1 line that you edited by hand", other: "2 lines that you edited by hand" },
  "libraryDelete.lost.backupEdits": { args: {}, one: "1 line that you edited by hand in the previous version", other: "2 lines that you edited by hand in the previous version" },
  "libraryDelete.lost.setAside": { args: {}, one: "1 copy of a damaged file that this app set aside", other: "2 copies of damaged files that this app set aside" },
  "libraryDelete.lost.batch": { args: {}, one: "1 finished item of this video in the batch", other: "2 finished items of this video in the batch" },
  "batch.countdown.sleepAfter": { args: {}, one: "second.", other: "seconds." },
  "batch.countdown.shutdownAfter": { args: {}, one: "second.", other: "seconds." },
  "player.foot.edited": {
    args: {},
    one: "1 subtitle edited. Edits are kept when you translate again.",
    other: "2 subtitles edited. Edits are kept when you translate again.",
  },
  "player.failedNote": {
    args: { parts: "X" },
    one: "1 subtitle failed to translate: X. The model's answers failed the checks several times, for example by mixing in Japanese or having the wrong length.",
    other: "2 subtitles failed to translate: X. The model's answers failed the checks several times, for example by mixing in Japanese or having the wrong length.",
  },
  "player.failedNoteZh": {
    args: { parts: "X" },
    one: "1 subtitle failed to translate: X. The model's answers failed the checks several times, for example by leaving Chinese in or having the wrong length.",
    other: "2 subtitles failed to translate: X. The model's answers failed the checks several times, for example by leaving Chinese in or having the wrong length.",
  },
  "terms.conflict.intro": {
    args: {},
    one: "1 term is translated differently by the lists that are on. Pick the translation to use.",
    other: "2 terms are translated differently by the lists that are on. Pick the translation to use for each.",
  },
  "terms.count": { args: {}, one: "1 term", other: "2 terms" },
  "terms.fix.fixed": { args: {}, one: "1 line was fixed. It is saved as your own edit.", other: "2 lines were fixed. They are saved as your own edits." },
  "terms.fix.offered": { args: {}, one: "1 line has a suggestion. It changes only if you apply it.", other: "2 lines have a suggestion. They change only if you apply them." },
  "terms.fix.looked": { args: {}, one: "1 line was checked.", other: "2 lines were checked." },
  "terms.fix.unchecked": { args: {}, one: "1 line could not be checked and stays as it was.", other: "2 lines could not be checked and stay as they were." },
  "terms.imported": { args: { name: "X" }, one: "Imported \"X\" with 1 term.", other: "Imported \"X\" with 2 terms." },
  "terms.more": { args: {}, one: "Show 1 more row", other: "Show 2 more rows" },
  "terms.pick.on": { args: {}, one: "1 on", other: "2 on" },
  "redoRange.lines": { args: {}, one: "1 subtitle line in this part is replaced.", other: "2 subtitle lines in this part are replaced." },
  "redoRange.count": { args: {}, one: "1 line", other: "2 lines" },
  "redoRange.failed": {
    args: { langs: "English" },
    one: "1 new line could not be translated into English. The player marks it as a failed translation, so you can try it again there.",
    other: "2 new lines could not be translated into English. The player marks them as failed translations, so you can try them again there.",
  },
  "redoRange.edits": {
    args: {},
    one: "1 line that you edited by hand is in this part and is replaced.",
    other: "2 lines that you edited by hand are in this part and are replaced.",
  },
  "retranslate.changed": { args: {}, one: "1 line translated again", other: "2 lines translated again" },
  "retranslate.same": { args: {}, one: "1 line came back the same", other: "2 lines came back the same" },
  "retranslate.kept": {
    args: {},
    one: "1 line kept as it was, because the model's answers failed the checks",
    other: "2 lines kept as they were, because the model's answers failed the checks",
  },
  "retranslate.notDone": {
    args: {},
    one: "1 line not done, because the model stopped answering",
    other: "2 lines not done, because the model stopped answering",
  },
};

const say = plural as (locale: "en", base: PluralBase, n: number, args: Pin["args"]) => string;

describe("English plurals", () => {
  for (const [base, pin] of Object.entries(PINS) as [PluralBase, Pin][]) {
    it(`${base} reads right for one and for two`, () => {
      expect(say("en", base, 1, pin.args)).toBe(pin.one);
      expect(say("en", base, 2, pin.args)).toBe(pin.other);
    });
  }
});
