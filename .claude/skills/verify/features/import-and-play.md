# Import and play

A user pastes a video path, presses 匯入, watches a progress bar with the current step name, and then sees the video with the subtitles below it and a cue list beside it.

## Sub-features

- `import-form` accepts a typed path and enables 匯入 only with a non-empty path.
- `import-progress` shows a bar that follows the job's server-sent events and names the step (擷取音訊, 偵測語音, 語音辨識, 斷句, 翻譯成繁體中文, 輸出字幕, 重點摘要).
- `source-pick` the 影片語言 select (`source-lang` in the import bar, `add-default-source` and `add-row-source` in the add dialog) offers 自動 (the resting choice), 英文, 日文, 日文與英文混合 and 中文. Picking the mixed one shows the note 「日英混合影片預設輸出繁體中文字幕，其他字幕語言都是實驗性。需要 Qwen3 模型檔（24 GB 的模型組會安裝）。」 and its subtitle language menu offers 繁體中文 and twelve experimental languages, never 日文 (`source-note` in the import bar, `add-source-note` in the dialog), and the job body carries `source_lang: "ja+en"`.
- `source-unavailable` when `GET /api/languages` lists `ja+en` with `available: false` (reason `missing_files` or `cpu`), the mixed option is `disabled` and its text says why. The tag 日英混合 shows in the library (`lib-src-<id>`) and the queue (`qsrc-<id>`) for a mixed project.
- `source-detect` the video language picker rests on 自動 (value `""`) until the person picks one. After a path is typed into `video-path` (on any screen but the progress screen, and for each file row in the add dialog) the window waits 500 ms, asks `POST /api/languages/detect` and shows `detect-note` (`data-state` `running`, then `done` with `data-detected` `en`, `ja`, `ja+en` or `zh`) under the toolbar. A clear guess shows in the picker; a hand choice that differs from it shows `detect-hint` with the button `detect-switch` (`add-row-detect`, `add-row-hint`, `add-row-switch` in the dialog). A CPU profile is never detected (503, about 10 s a piece). In the player the picker is always in `source-bar`, labelled 新匯入的影片語言. `node app/e2e/p24c-lanes.mjs pick|unavailable <projects> <clips> <shots>` drives it (see the lane's header for its env). It types the paths of three long talks, so it needs `P24C_JA_TALK`, `P24C_MIXED_TALK` and `P24C_EN_TALK` (a row is skipped when its variable is unset) and writes the review PNGs of those to `P24C_MEDIA`, outside the repo.
- `import-language` a new video (no finished subtitles, no running job) from the toolbar or a drop never starts with a language nobody picked or heard. `language-gate` (`data-phase` `detecting`, `asking` or `differs`) stands in front of the run, with `language-gate-cancel`, `language-gate-extra` (do not wait, or keep the pick), `language-gate-confirm` and the radios `gate-lang-<code>`, none preselected. A clear guess with no hand pick goes on by itself, and the progress screen names it in `importing-source`. A pick that agrees, or that the guess cannot judge, goes on too. A hand pick lasts for one new video. A finished video opens at once. The add dialog holds its button until every new row has a language (`add-language-status`), needs a pick for a folder, asks once about a differing pick, and keeps the language of a finished video. To drive a drop, emit `tauri://drag-drop` with `{paths, position}` through `__TAURI_INTERNALS__.invoke("plugin:event|emit", ...)`.
- `import-cached` goes straight to the player when the project is already translated.
- `play-below` puts the subtitle area under the video, not over it.
- `shutdown` kills the backend and its ASR children when the window closes.

## How to get to it (user POV)

- Launch the app, wait for 後端已就緒, type the path, press 匯入.
- 選擇檔案 opens the native picker and fills the same field.

## Driving it with app/e2e

Preconditions: release exe built, projects folder prepared (see README), GPU free for a new video.

- **Import.** `node app/e2e/import-play.mjs <projects> <video> <shots>`. Fills `video-path`, clicks `import`. `importing` appears for a new video with `step-name` and `percent` rising. Then `video` and `cue-list` appear.
- **Below the video.** The script reads the rectangles. `subtitle` top is at or below `video` bottom. Output line starts with PASS.
- **Progress samples.** `lanes.mjs` samples `step-name` and `percent` every 0.5 s into `progress-samples.json`. At least four distinct step names and a non-decreasing percent.
- **Shutdown.** The script closes the window with `CloseMainWindow`, waits 1.5 s, then `strayProcesses()` is empty.

## Gotchas

- A new video runs the full pipeline (about 6 minutes for 38 minutes of audio on an RTX 4090). Use a copied projects folder for quick checks.
- A project is keyed by the hash of the video path, so a copy of a video at another path is a new project.
- The cached path shows no progress bar, so it cannot prove `import-progress`.
- Another agent's `llama-server` can be running. It is not ours. Check its command line before calling it a leak.
