# Playlists

`node app/e2e/playlist-lanes.mjs <projects-dir> <videos-dir> <user-data> <shots-dir> [port]` drives every lane below with no model run. The ids are read from `app/src/playlists`.

## Sub-features

- `playlist-shelf` the top of the library (`playlists`) has `playlist-new`, which opens a name box (`playlist-new-name`, `-submit`, `-error`). A name another list has, whatever its case or outer spaces, is refused before it is sent. Each list is a button `playlist-<id>` with its count. A press shows the list's videos (`playlist-panel`, `data-list`) in place of the other library sections, and `playlist-close` brings them back.
- `playlist-panel` the name, the count, `playlist-continue`, `playlist-rename` (box `playlist-rename-name`), `playlist-delete` (question `playlist-delete-dialog`, the videos stay), the line `playlist-last` with the video last opened from the list and where it stopped, and the rows `pl-entry-<n>` (`data-project`, `data-last`, `data-missing`). A row has the handle `pl-grip-<n>`, the open button `pl-play-<n>`, `pl-missing-<n>` for a video whose file is gone, and `pl-remove-<n>`. Drag a row, or press ArrowUp or ArrowDown on its handle, to move it. The focus stays on the handle and `playlist-said` says the new place.
- `playlist-continue` opens the video last opened from the list at its own saved place. When that video was watched to its end, or its file is gone, it opens the next one that can play. Before any video was opened from the list it says 播放 and opens the first one that can play.
- `playlist-plays-on` a video opened from a list has the list's previous and next videos on `ctl-prev` and `ctl-next`, and at its end the next one plays. A video opened any other way keeps the play queue.
- `add-to-playlist` the list button on a library card (`<kind>-playlist-<id>`) opens a dialog with one check box a list (`add-to-playlist-<list id>`) and a name box (`add-to-playlist-new`) that makes a list with the video in it.
- `batch-into-playlist` the batch add dialog has `add-playlist`: 不加入, each list, or 新增播放清單… with the name box `add-playlist-name`. Each video joins the list when its subtitles are done, in the order the videos were added. A new list is made when the dialog is submitted. A video that could not be written into the list waits for the next start. Clearing the finished queue items (`DELETE /api/queue/finished` answers `{removed, kept}`) keeps such an item until the write works, says once in a toast why it stayed (`batch.clearKept`) and does not add the failure to the problem log again, and taking the video in or out of the list by hand ends the waiting, so the next start does not put it back.
- `playlist-storage` the lists are in `playlists.json` in the user data folder. Deleting a video from the library takes it out of every list. A damaged file is set aside as `playlists.json.damaged-*` and said in the problem log, and the library stays.

## How to get to it (user POV)

- The library on the home screen, or the library tab of the player.
- The batch add dialog: drop several files on the window, or 加入影片.

## Gotchas

- The lane needs finished projects whose steps are cached for the user data folder the window uses: run `scripts/make_p26b_seed.py OUT NAME zh-TW` for `festival-01`, `festival-02`, `festival-03`, `lantern-04` and `lantern-05` with that `VST_USER_DATA`. A user data folder with empty stand-in files where the resolver looks for the models and runtimes is enough, and the lane skips the first-run wizard.
- The lane deletes a project and renames a video for a while: copy the projects folder for each run.
- A video joins a list when its queue item ends with subtitles, so a queue left paused fills nothing.
