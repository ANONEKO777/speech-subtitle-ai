# Library delete, speech recognition again, summary note, window language, supported languages, icon color

No `app/e2e` lane drives these yet. The ids and texts below are read from the source (`app/src/deletion`, `app/src/rerun`, `app/src/player/Library.tsx`, `app/src/summary/SummaryView.tsx`, `app/src/settings`), so a driver written from this page still has to prove each one in the real window.

## Sub-features

- `library-delete` the bin button on a library card (`<kind>-delete-<id>`, `kind` is `recent` or `lib`; `unfinished-delete-<id>` and `unreadable-delete-<id>` for the other two kinds of row) asks first. The question lists what is lost (`delete-lost`), says the video file stays (`delete-video`) and that exported files stay, and notes files this app did not make (`delete-kept`) or a linked data folder (`delete-linked`). A running job, a queued item or a burn-in export on that video refuses with a notice (`delete-refusal`). If what the video holds changed after the question was shown, nothing is deleted (`delete-changed`). Only the app's own project data goes: the video and the exported files must still exist afterwards.
- `rerun-notice` a project made by an earlier recognition shows the chip `<kind>-older-<id>` on its card and the banner `older-banner` with `older-run` and `older-dismiss`. A run in progress shows `<kind>-rerunning-<id>` and `rerun-progress` (`rerun-percent`, `rerun-step`, `rerun-cancel`).
- `rerun-dialog` the action 重新辨識這部影片 (on every card and in the player) opens a question that says what will be made again (`rerun-what`), that edits are replaced (`rerun-facts`), whether a backup exists and will be deleted (`rerun-has-backup`, `rerun-backup-only`), and whether text goes to a cloud address (`rerun-cloud`). The current subtitles stay until the new ones are complete, and the replaced ones become one backup (`backup-line`). `put-back` opens a second question (`put-back-langs`, `put-back-lost`, `put-back-source`) that swaps the backup and the current subtitles. A stopped run offers `rerun-continue`.
- `summary-ai-note` under the summary the line `summary-ai-note` says the summary is AI-generated and may contain errors (the catalog key `summary.aiNote`).
- `ui-language` Settings, 語言 (`language-section`): the select `ui-language` offers automatic, 繁體中文, English, 简体中文 and 日本語. The two machine translated ones carry the words 機器翻譯 in their name. A change applies at once (`language-saved`).
- `supported-languages` Settings, 支援語言 (nav `section-languages`, section `langs-section`): one card per video language (`langs-source-<code>`, `data-ready` true or false) from `GET /api/languages` `sources`. Each card lists its subtitle languages as chips in `langs-supported-<code>` and `langs-experimental-<code>`, its default (`langs-default-<code>`) and what it needs (`langs-needs-<code>`). A video language this computer cannot process now shows `langs-not-ready-<code>` and the reason `langs-reason-<code>` (the same words as the import picker), and its lists are dimmed. With no Qwen3 files in the data folder `ja+en` is not ready (`missing_files`); with them installed and a GPU profile it is ready. `ja+en` lists 1 supported (繁體中文) and 12 experimental languages. `langs-legend` and `langs-limits` follow the cards. The settings page is reachable by keyboard: Tab to the nav button and press Enter.
- `icon-color` Settings, App 圖示 (`icon-section`): a set of color pairs. Choosing one shows `icon-saved` or `icon-partly` and the note `icon-note`, which says what changes on this platform (Windows: window, taskbar button and shortcuts the installer made; Mac: the Dock while the app is open).

## How to get to it (user POV)

- Library tab, a card, the bin or the recognition-again action.
- The gear button, then the language page, the supported languages page or the icon page.

## Gotchas

- Run a delete only on a disposable projects folder. It is permanent.
- Running recognition again is a full run of speech recognition, translation and summary: it needs the GPU free (see the README of this directory), and it replaces the project's subtitles when it finishes. Use a copy.
- The icon color changes the Start menu and desktop shortcuts the installer made. Do not run that on the operator's own install.
