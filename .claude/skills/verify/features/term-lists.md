# Term lists

A person keeps named term lists (專有名詞表) in Settings, turns some on for a translation, and the model keeps to their wording. After a translation with lists on, a stretch of a line that looks like a listed translation and is none (德德大王 where 帝帝帝大王 is listed) is replaced, and the fixes show in a review panel. "Correct with term lists" in the player does the same on a finished translation and also lets the model judge lines whose original says a listed term more often than the translation has it. Every fix is saved as the person's own edit.

## Sub-features

- `terms-section` Settings, `section-terms`: the list of lists (`terms-list-<id>`, `terms-new`, `terms-import`, `terms-empty`), and the editor (`terms-editor`: `terms-name`, a row per entry `terms-row-<n>` with `terms-said-<n>`, `terms-wanted-<n>-<lang>` and `terms-note-<n>`, `terms-add-row`, `terms-add-lang`, `terms-col-<lang>`, `terms-remove-lang-<lang>`, `terms-row-delete-<n>`, `terms-filter`, `terms-problems`, `terms-save`, `terms-back`, `terms-delete`). A new list opens with one empty row. Saving a list shows `terms-status`. Leaving the editor with an unsaved draft asks first (`terms-discard-confirm`, `terms-discard-yes`), and leaving Settings by the side nav or going home with an unsaved draft asks or keeps the draft.
- `terms-files` import (`terms-import`, a CSV or JSON text) and export (`terms-export-csv`, `terms-export-json`). A CSV cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'` on export, and import removes it, so export then import gives the same list. `|` and `\` inside a spelling are written `\|` and `\\`. Control characters are refused and `terms-error` says why.
- `term-pick` the picker `TermListPick` (`term-pick`, `term-pick-popover`, `term-pick-list-<id>`, `term-pick-manage`, `term-pick-error`). It sits on the import page, in the batch add dialog and, compact, in the player's language row. When two lists that are on write a term differently, `term-conflicts` lists each as `term-conflict-<key>` with one radio per list (`term-conflict-<key>-<list id>`) and the chosen one decides. The video remembers its lists, so adding a language, the dialog that runs recognition again and translating a line again use them.
- `terms-correct` the player button "Correct with term lists" (`terms-correct`, disabled with a reason in `title` when no list is on or a run is going). While it runs, `term-fix-run` shows the percent and `term-fix-cancel` stops it. `term-fix-error` shows a failure.
- `term-fix-panel` the review panel (`TermFixPanel.tsx`): `term-fix-panel`, `term-fix-counts`, `term-fix-none`, a row per fix `term-fix-row-<id>` (`data-state` is `applied`, `undone` or `changed`) with `term-fix-seek-<id>`, `term-fix-state-<id>`, `term-fix-undo-<id>` and `term-fix-redo-<id>`, then `term-fix-undo-all` and `term-fix-done`. A review made by itself after a translation (report `auto: true`) shows `term-fix-auto`, which says to add the word to a list to keep it. The panel stays after a restart until `term-fix-done`.
- `term-auto-fix` after every translation with lists on (import, batch queue, add a language, the rerun dialog) and after "translate this line again" (only on the lines that changed), a stretch that looks like a listed translation and is none is replaced. Ordinary words (魔王, 國王, 大王 alone, 王子) are left. A word the person added to a list is kept. Lines the person edited by hand are not touched. Listed translations shorter than 3 CJK characters or 4 Latin letters are not searched.

## How to get to it (user POV)

- The gear button, then 專有名詞表, to make, import and export lists.
- The picker on the import page, the batch add dialog and the player, to turn lists on for a video.
- The spell-check button in the player's language row, for "Correct with term lists".

## Driving it with app/e2e

- `VST_USER_DATA=<folder with the Qwen3 model and llama.cpp> node app/e2e/term-lists.mjs <projects> <video> <shots>` is the real-window lane with the real model. It makes two lists (one with 德德德大王 for King Dedede, one with 帝帝帝大王), turns both on, shows the conflict and picks the second list's wording, translates the video it is given, plants a wrong term by hand (德德大王), runs "Correct with term lists", checks the row and the other lines, undoes the fix, closes the window, reopens it and checks the panel and the undone fix survived, then redoes it. It prints PASS or FAIL per check and exits 1 on a failure.
- It is being extended to check the automatic fix after the translation and four cases: a line with one right and one wrong mention, a line with only a wrong one, 魔王 (a near-miss that must stay), and a 德德大王 the person added to a list (kept). Read the script for what it checks now, and do not report a case as proven that it does not yet drive.
- It needs the GPU free (`tasklist | grep -iE "whisper-cli|crispasr|llama-server"` exits 1) and takes minutes. Use a disposable projects folder. It reads `VST_CDP_PORT` (default 9335).

## Gotchas

- The translation is made by a real model, so the exact words vary. The lane reads the cue text and picks a line that names the king once. Proving the rule itself (what counts as alike, what is left) is done by the unit tests of `backend/core/term_miss.py`, not by the window.
- `terms-correct` does not run when no list is on, so turn a list on in the picker first.
- Undo of a fix does nothing to a line the person edited afterwards (`data-state="changed"`).
