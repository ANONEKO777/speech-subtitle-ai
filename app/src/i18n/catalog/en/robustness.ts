/** F5: the robustness findings of the second audit. */
export const robustness = {
  "notice.service.diskFull": "The disk is full, so this was not finished. Free some space on the disk, then try again. ({error})",
  "notice.service.operationFailed": "The computer could not carry out a file or system operation, so this was not finished: {error}",
  "notice.profile.why.gpuProbeFailed": "Why:           The graphics card could not be checked (nvidia-smi did not answer), so GPU runtimes are not used.",
  "notice.run.gpuUnchecked": "The graphics card could not be checked (nvidia-smi did not answer), so this video is processed on the CPU, which is much slower. To try the graphics card again, cancel this video and start it again.",
  "notice.switch.gpuUnchecked": "The graphics card could not be checked, so it is not known whether this machine has the {need} MiB of VRAM that “{profile}” needs. The self-test will fall back to the CPU if the GPU cannot run it.",
  "hw.gpuUnchecked": "The graphics card could not be checked",
  "summary.make": "Make the summary",
  "app.summaryBlocked": "This video is being processed. You can make the summary once it finishes.",
  "app.summaryFailed": "Couldn't make the summary: {reason}",
  "progress.summaryOnly": "Only the summary is made. The subtitles and the translation are not redone.",
  "player.lib.unfinished": "Unfinished",
  "player.lib.stoppedStep": "Stopped at: {step}",
  "player.lib.resume": "Resume",
  "batch.state.noSummary": "Subtitles ready, no summary",
  "summary.failed": "The summary could not be made. The subtitles are not affected.",
  "app.summaryNotMade": "The subtitles are ready, but the summary could not be made. You can make it on the Summary tab.",
} as const;
