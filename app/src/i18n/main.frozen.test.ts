import { describe, expect, it } from "vitest";
import { CATALOGS } from "./catalog";

/**
 * Traditional Chinese and English look and read exactly as they did on main `bd8c6cd`, before W5 released
 * Simplified Chinese and Japanese. Two fixtures hold main's text: `main.catalog.fixture.json` (every zh-TW and
 * en entry) and `main.styles.fixture.css` (the whole stylesheet). A change that must reach those two languages
 * means a person decides it, then refreshes the fixture from the new main with
 * `git show <main>:app/src/styles.css` and the same extraction as `.catalog`.
 */
const fs = (await import("node:fs" as string)) as { readFileSync: (path: URL, encoding: string) => string };
const read = (name: string) => fs.readFileSync(new URL(name, import.meta.url), "utf8");

/** Sentences the pre-release fixes added. Main has no text for them, in either language. */
const ADDED_BY_F1: Readonly<Record<string, string>> = {
  "notice.service.dataInUse": "F1: a second service on one data folder is refused",
  "notice.move.sameDirectory": "F1: a move onto the same folder under another name is refused",
  "notice.storage.setAside": "F1: an unreadable storage.json is moved aside and said",
  "notice.queue.setAside": "F1: a damaged queue is moved aside and said",
  "problems.label": "F1: names the banner of a set-aside file",
  "problems.dismiss": "F1: the button that closes it",
  "notice.run.folderNotAProject": "F1: a run refuses to replace files of a folder that is no project",
  "notice.run.inputIsOutput": "F1: a run refuses an input that it would write",
  "notice.refuse.keyForOtherAddress": "F1: a job does not send the key to an address it was not entered for",
};

/** Sentences of the first-run follow-ups. Main has no text for them, in either language. */
const ADDED_BY_F6: Readonly<Record<string, string>> = {
  "notice.download.unreachable": "F6: names the download host that cannot be reached",
  "notice.download.waiting": "F6: said while a download retries and no data arrives",
  "app.cpuRun": "F6: the progress screen says that the run uses the processor",
};

/** Keys main did not have, in both languages. */
const ADDED: Readonly<Record<string, string>> = Object.fromEntries(
  [
    "bundled.noUpdate",
    "bundled.text",
    "lic.ffmpegInApp.a",
    "lic.ffmpegInApp.b",
    "lic.ffmpegInApp.c",
    "notice.render.noH264MacBundled",
    "notice.runtime.insideTheApp",
    "notice.updates.inTheApp",
  ].map((key) => [key, "R3a: new text for the programs inside the Mac app"]),
);

const ADDED_BY_R3B: Readonly<Record<string, string>> = {
  "notice.shell.update.moveToApplications": "R3b: a Mac app run from a read-only place says to move it to Applications",
};

/** Sentences the audit follow-ups added. */
const ADDED_BY_F2: Readonly<Record<string, string>> = {
  "notice.settings.keyNoAddress": "F2: a saved key with no recorded address is not said to have moved",
  "llm.err.keyNoAddress": "F2: the same, in the settings form",
  "notice.storage.partlyKept": "F2: the valid entries of a damaged storage.json are kept",
  "notice.storage.folderLost": "F2: a models folder that cannot be kept is named",
  "notice.service.dataUnusable": "F2: a data folder that cannot be locked ends the start with a reason",
  "notice.queue.cannotSetAside": "F2: a damaged queue that cannot be moved ends the start with a reason",
  "notice.player.stillNoPicture": "F2: a screenshot where no picture is says so",
  "llm.ollamaElsewhere": "F2: an Ollama address of another computer is warned about",
  "notice.shell.file.networkNotPicked": "F2: a typed network path is opened only after a dialog picked it",
  "notice.shell.backend.missing": "F2: an installed app that lacks its backend says so and runs nothing else",
  "notice.project.setAside": "F2: a damaged project.json is moved aside and the video imports again",
  "notice.project.unreadable": "F2: a project.json from another version is refused, not touched",
  "notice.batch.folderUnreadable": "F2: a folder that cannot be listed is named and the rest is queued",
  "notice.batch.badName": "F2: a name that cannot be stored is skipped",
};

/** Sentences added with running speech recognition again. */
const ADDED_BY_RR3: Readonly<Record<string, string>> = {
  "notice.rerun.filesInUse": "RR3: the swap of a rerun that a held file stops",
  "notice.rerun.noSpace": "RR3: a rerun that the disk has no room for",
  "notice.rerun.noBackup": "RR3b: putting back where no rerun left a backup",
  "notice.rerun.backupChanged": "RR3b: putting back a backup that is no longer the one shown",
};

/** Sentences of the second release polish batch. */
const ADDED_BY_PL2: Readonly<Record<string, string>> = {
  "notice.queue.rowsUnreadable": "PL2: queue rows that cannot be read are said, not only skipped",
  "notice.rerun.swapNoSpace": "PL2: a full disk at the swap is not said to be a file in use",
};

/** Sentences added with the speech pin. */
const ADDED_BY_RR1: Readonly<Record<string, string>> = {
  "notice.project.recordLost": "RR1: a folder whose record cannot account for its translations is left as it is",
  "notice.run.sourceSubsMissing": "RR1: a translated project is not recognized again when its source cues are gone",
};

/** Sentences and names added with Chinese as a video language. */
const ADDED_BY_Z2: Readonly<Record<string, string>> = {
  "notice.job.sourceLocked": "Z2: a job may not change the video language of a translated project",
  "notice.job.scriptLocked": "Z2: the same for the Chinese character setting",
  "source.label.zh": "Z2: the name of Chinese as a video language",
  "source.tag.zh": "Z2: the tag of a Chinese video",
  "source.note.zh": "Z2: what a person is told after picking Chinese",
  "source.keepScript": "Z2: the switch that keeps the recognised characters",
  "source.keepScriptTitle": "Z2: what the switch does",
  "player.failedNoteZh.one": "Z2: why a cue of a Chinese video fails",
  "player.failedNoteZh.other": "Z2: the same for several",
};

/** F4 replaced a refusal that most of its causes no longer reach with one that says what to do. */
/** A mixed Japanese and English talk reaches more subtitle languages than Traditional Chinese. */
const CHANGED_BY_MX: Readonly<Record<string, string>> = {
  "source.note.mixed": "MX: the mixed talk is no longer Traditional Chinese only; its other languages are experimental",
};

const CHANGED_BY_F4: Readonly<Record<string, string>> = {
  "notice.engine.nonAsciiPath": "F4: removed, a data folder in any script now works",
  "notice.engine.unopenablePath": "F4: a file of the person's own whose name cannot be given to an engine",
};

/** Catalog keys that differ from main on purpose, each with the reason. W5 added no zh-TW or en text; P67 fixed these. */
const ADDED_BY_F5: Readonly<Record<string, string>> = {
  "notice.service.diskFull": "F5: a full disk is answered inside CORS and said",
  "notice.service.operationFailed": "F5: any other system error is answered inside CORS and said",
  "notice.profile.why.gpuProbeFailed": "F5: nvidia-smi that gives no answer is not said to be no card",
  "notice.run.gpuUnchecked": "F5: a job on the CPU for that reason says so",
  "notice.switch.gpuUnchecked": "F5: a switch to a GPU profile does not claim there is no card",
  "hw.gpuUnchecked": "F5: the hardware card says the check failed",
  "summary.make": "F5: a summary that never finished can be made from the player",
  "app.summaryBlocked": "F5: why the summary cannot be made now",
  "app.summaryFailed": "F5: the summary could not be started",
  "progress.summaryOnly": "F5: what a summary-only run does",
  "player.lib.unfinished": "F5: videos a run started on and never translated are listed",
  "player.lib.stoppedStep": "F5: where such a video stopped",
  "player.lib.resume": "F5: goes on with it",
  "errors.backendLost": "F5: the app restarts the service by itself, so the message no longer asks for an app restart",
};

const ADDED_BY_FU1: Readonly<Record<string, string>> = Object.fromEntries(
  ["errors.fileUnopenable", "errors.mediaUnreadable", "errors.audioUnextracted", "errors.componentsMissing", "errors.details", "errors.openSettings"].map((key) => [
    key,
    "FU1: new, the plain words for a technical import failure",
  ]),
);
const ADDED_BY_FU1F: Readonly<Record<string, string>> = {
  "errors.windowFailed": "FU1f: new, what a window whose screen failed shows instead of going blank",
  "errors.reload": "FU1f: new, the button that reloads that window",
};
const ADDED_BY_FU3: Readonly<Record<string, string>> = {
  "batch.state.noSummary": "FU3: new, a failed batch row whose subtitles are finished",
  "summary.failed": "FU3: new, the summary tab says that making the summary failed",
  "app.summaryNotMade": "FU3: new, the player says on opening that the summary failed",
};

const ADDED_BY_IP: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("appicon.") || key.startsWith("notice.shell.icon."))
    .map((key) => [key, "IP: new, the choice of the app icon's color"]),
);

const ADDED_BY_PL1: Readonly<Record<string, string>> = Object.fromEntries(
  [
    "queue.finishedNoSummary",
    "update.installingMac",
    "notice.shell.update.badSignatureMac",
    "notice.shell.update.incompleteMac",
    "notice.shell.update.notUpdateInfoMac",
  ].map((key) => [key, "PL1: new, the batch report's missing summaries and the Mac's update wording"]),
);

const ADDED_BY_RR4: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("rerun."))
    .map((key) => [key, "RR4: the window of running speech recognition again"]),
);

/** Sentences added so that no import takes a video language nobody picked or heard. */
const ADDED_BY_LD: Readonly<Record<string, string>> = {
  ...Object.fromEntries(
    [
      "source.auto",
      "import.sourceNext",
      "gate.title",
      "gate.start",
      "gate.choose",
      "gate.chooseNow",
      "gate.startNow",
      "gate.keep",
      "detect.failed",
      "detect.noSpeech",
      "detect.folder",
      "app.runSource",
      "app.runSourceDetected",
      "batch.keepsLanguage",
      "batch.needsLanguage",
      "batch.detecting",
      "batch.differs",
      "batch.addAnyway",
      "batch.addNoWait",
    ].map((key) => [key, "LD: new, the language of a new import is picked, heard or asked for"]),
  ),
  "detect.mixedCannot": "LD: a talk in two languages that cannot run here is no longer given one of them by itself",
};

const ADDED_BY_DEL: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("libraryDelete.") || key.startsWith("notice.delete."))
    .map((key) => [key, "DEL: new, deleting a video from the library"]),
);

const ADDED_BY_PL3: Readonly<Record<string, string>> = {
  "gate.replaced": "PL3: new, an import that another one replaced says so",
};

const ADDED_BY_PL4: Readonly<Record<string, string>> = {
  "errors.noSound": "PL4: a video with no sound, said without the step's name",
  "errors.hostUnreachable": "PL4: an unreachable download host, said without the system's error",
  "asset.kind.asr": "PL4: a model's job in words, not its id",
  "asset.kind.aligner": "PL4: the same",
  "asset.kind.vad": "PL4: the same",
  "asset.kind.llm": "PL4: the same",
};

/** V3L added 64-bit Linux: the sentence for a machine the app does not run on names it, and Linux has its own. */
const CHANGED_BY_V3L: Readonly<Record<string, string>> = {
  "notice.platform.unsupported": "V3L: Linux on x86_64 is supported now; Linux on ARM is not",
  "import.pathPlaceholderLinux": "V3L: the path example of a Linux window",
  "storage.placeholder.linux": "V3L: the models folder example of a Linux window",
  "lic.ffmpegLinux.b": "V3L: where the Linux app keeps its FFmpeg",
  "lic.ffmpegLinux.d": "V3L: where the Linux app keeps THIRD_PARTY.md",
  "notice.fonts.noChineseLinux": "V3L: no Chinese font on Linux says how to install Noto CJK",
  "notice.fonts.noJapaneseLinux": "V3L: the same for Japanese",
  "notice.render.noH264Linux": "V3L: an ffmpeg with no OpenH264 on Linux",
  "notice.selftest.noVulkanDevice": "V3L: the self-test of a Vulkan GPU profile",
  "notice.selftest.vulkanSeen": "V3L: the same",
  "notice.selftest.whisperUsedCpuVulkan": "V3L: the same",
  "hw.noGpu.linux": "V3L: no graphics card on Linux names AMD as well as NVIDIA",
  "profile.blurb.gpu-24gb.linux": "V3L: the 24 GB profile card on Linux names Vulkan and an AMD example",
  "profile.blurb.cpu.linux": "V3L: the processor-only card on Linux names AMD as well as NVIDIA",
  "notice.profile.why.noGpuLinux": "V3L: on Linux the app also looks for an AMD card, so the line says so",
  "notice.profile.why.gpuProbeFailedLinux": "V3L: the same, when nvidia-smi gave no answer",
  "notice.switch.noGpuLinux": "V3L: the same, for a switch to a GPU profile",
  "notice.run.gpuUncheckedLinux": "V3L: the same, for a job that runs on the CPU for that reason",
};

const ADDED_BY_V3G: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("terms.") || key.startsWith("notice.terms."))
    .map((key) => [key, "V3G: new, the term lists and correcting a translation with them"]),
);

const ADDED_BY_V3P: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("playlist.") || key.startsWith("notice.playlists."))
    .map((key) => [key, "V3P: new, playlists that remember where the person stopped"]),
);

const ADDED_BY_V3B: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("retranslate."))
    .map((key) => [key, "V3B: new, asking the model to translate subtitle lines again"]),
);

const ADDED_BY_V3Z: Readonly<Record<string, string>> = {
  "player.failedSource": "V3Z: a failed line that kept the speaker's own words is counted in the failed note",
  "player.failedSourceTitle": "V3Z: the mark on such a line",
};

const ADDED_BY_V3Z2: Readonly<Record<string, string>> = {
  "batch.clearKept.one": "V3Z2: clearing finished items says why one stayed in the queue",
  "batch.clearKept.other": "V3Z2: the same, for several",
};

const ADDED_BY_V4C: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("rangeBurn.") || key.startsWith("notice.player.range"))
    .map((key) => [key, "V4C: new, burning subtitles into a part of the video picked on a timeline"]),
);

/** Recognizing a chosen part of the video again, picked on the range picker's timeline. */
const ADDED_BY_REDO: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("redoRange."))
    .map((key) => [key, "REDO: new, recognizing a chosen part of the video again"]),
);

/** The settings section that lists the supported video and subtitle languages. */
const ADDED_BY_V4L: Readonly<Record<string, string>> = Object.fromEntries(
  Object.keys(CATALOGS.en)
    .filter((key) => key.startsWith("langs."))
    .map((key) => [key, "V4L: the supported languages section"]),
);

/** A damaged VAD model is said in plain words, with the way to put it right. */
const ADDED_BY_UF: Readonly<Record<string, string>> = {
  "errors.componentsDamaged": "UF: new, a component that cannot be loaded is damaged, and Settings repairs it",
  "notice.resolve.vadDamaged": "UF: new, the VAD model file that onnxruntime cannot load",
};

/** One part of a video recognised again (redo-range, backend half). */
const ADDED_BY_REDO_BE: Readonly<Record<string, string>> = {
  "notice.redo.noSpeech": "REDO: new, the part had no speech, so nothing changed",
  "notice.redo.rangeBad": "REDO: new, a part that is not one of the video",
  "notice.redo.rangeShort": "REDO: new, a part under a second, too short to recognize again",
  "notice.redo.noUndo": "REDO: new, an undo with nothing to put back",
};

/** The profiles said that the app runs both models at once, and that some profiles have a shorter context. It does neither. */
const CHANGED_BY_D4: Readonly<Record<string, string>> = {
  "profile.name.metal-32gb-parallel": "D4: this profile runs like the default one, so its name says so",
  "noticeWord.metal-32gb-parallel": "D4: the same name",
  "notice.profile.label.metal-32gb-parallel": "D4: the same, in the reasons of a profile",
  "profile.blurb.metal-32gb-parallel": "D4: the two models take turns on this profile too",
  "profile.blurb.gpu-8gb": "D4: the context is the same on every profile",
  "profile.blurb.metal-16gb": "D4: the context is the same on every profile",
};

const CATALOG_ALLOWANCE: Record<"zh-TW" | "en", Readonly<Record<string, string>>> = {
  "zh-TW": {
    ...CHANGED_BY_V3L,
    ...ADDED_BY_V3G,
    ...CHANGED_BY_D4,
    "lic.ffmpeg.b": "PL4: a space between the licence name and the Chinese after it",
    ...ADDED_BY_V3P,
    ...ADDED_BY_V3B,
    ...ADDED_BY_V3Z,
    ...ADDED_BY_V3Z2,
    ...ADDED_BY_V4C,
    ...ADDED_BY_V4L,
    ...ADDED_BY_UF,
    ...ADDED_BY_REDO,
    ...ADDED_BY_PL4,
    ...ADDED_BY_PL3,
    ...ADDED_BY_DEL,
    ...ADDED_BY_LD,
    ...ADDED_BY_FU1,
    ...ADDED_BY_FU1F,
    ...ADDED_BY_IP,
    ...ADDED_BY_PL1,
    "notice.fonts.noChineseMac": "Z1: new, a burn of Chinese speech on a Mac with no Chinese font",
    "notice.fonts.noChineseWindows": "Z1: new, the same on Windows",
    ...ADDED_BY_F1,
    ...ADDED_BY_F6,
    ...ADDED_BY_PL2,
    ...ADDED_BY_Z2,
    ...ADDED_BY_RR1,
    ...ADDED_BY_RR3,
    ...ADDED_BY_RR4,
    ...ADDED_BY_REDO_BE,
    ...ADDED,
    ...ADDED_BY_F2,
    ...ADDED_BY_R3B,
    ...ADDED_BY_F5,
    ...ADDED_BY_FU3,
    ...CHANGED_BY_F4,
    ...CHANGED_BY_MX,
    "player.lib.queueAll": "P67: names the play queue (播放佇列), not the processing batch (佇列)",
    "player.osd.loopA": "P67: restores the dropped word, so it says that point A was set",
    "player.osd.offset": "P67: restores the dropped word, so it says that the subtitle timing moved",
    "storage.confirm.body.one": "P67: no 它們 for a count of 1",
    "storage.confirm.body.other": "P67: the same neutral wording as the singular, so the count never decides the pronoun",
    "setup.title": "F3: new, the home screen's card for a setup that did not finish",
    "setup.hint": "F3: new, as above",
    "notice.download.unpackHeld": "F3: new, the reason an unpacked program could not be put in place, and what to do",
    "download.state.held": "F3: new, a download that waits for another program to let go of the unpacked files",
    "download.heldHint": "F3: new, as above",
    "notice.download.readOnly": "H1: new, for a read-only file that was called locked by another program",
    "summary.aiNote": "SN: new, the operator's note that a summary is made by AI and may be wrong",
  },
  en: {
    ...CHANGED_BY_V3L,
    ...ADDED_BY_V3G,
    ...CHANGED_BY_D4,
    ...ADDED_BY_V3P,
    ...ADDED_BY_V3B,
    ...ADDED_BY_V3Z,
    ...ADDED_BY_V3Z2,
    ...ADDED_BY_V4C,
    ...ADDED_BY_V4L,
    ...ADDED_BY_UF,
    ...ADDED_BY_REDO,
    ...ADDED_BY_PL4,
    ...ADDED_BY_PL3,
    ...ADDED_BY_DEL,
    ...ADDED_BY_LD,
    ...ADDED_BY_FU1,
    ...ADDED_BY_FU1F,
    ...ADDED_BY_IP,
    ...ADDED_BY_PL1,
    "notice.fonts.noChineseMac": "Z1: new, a burn of Chinese speech on a Mac with no Chinese font",
    "notice.fonts.noChineseWindows": "Z1: new, the same on Windows",
    ...ADDED_BY_F1,
    ...ADDED_BY_F6,
    ...ADDED,
    ...ADDED_BY_F2,
    ...ADDED_BY_R3B,
    ...ADDED_BY_F5,
    ...ADDED_BY_FU3,
    ...CHANGED_BY_F4,
    ...CHANGED_BY_MX,
    ...ADDED_BY_PL2,
    ...ADDED_BY_Z2,
    ...ADDED_BY_RR1,
    ...ADDED_BY_RR3,
    ...ADDED_BY_RR4,
    ...ADDED_BY_REDO_BE,
    "notice.download.readOnly": "H1: new, for a read-only file that was called locked by another program",
    "noticeWord.apple-cpu": "P67: a profile reads as its name (as profile.name.*), not as its id",
    "noticeWord.cpu": "P67: a profile reads as its name, not as its id",
    "noticeWord.gpu-24gb": "P67: a profile reads as its name, not as its id",
    "noticeWord.gpu-8gb": "P67: a profile reads as its name, not as its id",
    "noticeWord.metal-16gb": "P67: a profile reads as its name, not as its id",
    "noticeWord.metal-32gb": "P67: a profile reads as its name, not as its id",
    "notice.switch.lowMemory": "P68: the profile's name is in quotes, as in the other three languages",
    "notice.switch.lowVram": "P68: the profile's name is in quotes",
    "notice.switch.noGpu": "P68: the profile's name is in quotes",
    "notice.switch.unknownMemory": "P68: the profile's name is in quotes",
    "setup.title": "F3: new, the home screen's card for a setup that did not finish",
    "setup.hint": "F3: new, as above",
    "notice.download.unpackHeld": "F3: new, the reason an unpacked program could not be put in place, and what to do",
    "download.state.held": "F3: new, a download that waits for another program to let go of the unpacked files",
    "download.heldHint": "F3: new, as above",
    "summary.aiNote": "SN: new, as for zh-TW",
  },
};

/** Rules of main that W5 rewrote for every window, each with the reason. Their replacement is checked below. */
const CSS_ALLOWANCE: Readonly<Record<string, { replacedBy: string; reason: string }>> = {
  ":lang(ja)": {
    replacedBy: ":where(:root:not(:lang(ja)) *):lang(ja)",
    reason: "the same declarations below the root of a window that is not Japanese; a Japanese window must not match its own root",
  },
};

const JAPANESE_TEXT = 'font-family: "Yu Gothic UI", "Yu Gothic", "Meiryo UI", "Meiryo", "MS Gothic", var(--font-sans);';

const CHINESE_STACKS =
  '--font-sans-hant: "Inter Variable", "Inter", "Segoe UI Variable Text", "Segoe UI", "Noto Sans TC", "Microsoft JhengHei UI", "Microsoft JhengHei", system-ui, sans-serif; --font-sans-hans: "Inter Variable", "Inter", "Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans SC", system-ui, sans-serif;';

/** Rules added for every window on purpose, each with the reason. They touch zh-TW and en only where a value exceeds what a real label needs. */
const CSS_ADDED_ALLOWANCE: Record<string, { body: string; reason: string }> = {
  ".error-body": {
    body: "flex: 1; min-width: 0; overflow-wrap: anywhere;",
    reason: "FU1: the text column of the import error, which can hold a long path",
  },
  ".error-body p": {
    body: "margin: 0;",
    reason: "FU1: its paragraphs",
  },
  ".error-body details": {
    body: "margin-top: var(--space-2);",
    reason: "FU1: the technical text under the message",
  },
  ".error-body details p": {
    body: "max-height: 160px; overflow: auto;",
    reason: "FU1: a tool's long output scrolls in place",
  },
  ".error-body > button": {
    body: "margin-top: var(--space-2);",
    reason: "FU1: the way to the settings",
  },
  ".window-failed": {
    body: "height: 100%; justify-content: center;",
    reason: "FU1f: the message a window shows when a screen failed, centered in the window",
  },
  ".source-pick.target-pick select": {
    body: "max-width: 240px; text-overflow: ellipsis;",
    reason: "P67: a language name longer than any real one (92 characters) pushed the toolbar wider; the longest real label is about 220 px",
  },
  ".side-langs select.lang-select": {
    body: "text-overflow: ellipsis;",
    reason: "P68: an experimental Chinese target in an English window needs up to 217 px in the 190 px side panel picker; a name that fits draws as before",
  },
  ".modal select.lang-select": {
    body: "max-width: 240px; text-overflow: ellipsis;",
    reason: "F8: a source that cannot be chosen says why in its option, which made each source select of the add dialog up to 643 px and the file names 0 px in English and Japanese; no choosable name is cut",
  },
  ".subtitle p[data-screens]": {
    body: "font-size: min(1em, calc((100cqw - 2 * var(--space-5)) / 25));",
    reason: "F8: in a 960 by 600 window a long Russian screen wrapped and the box scrolled over the source line; only the cues that have screens carry the attribute",
  },
  ".target-choice-list": {
    body: "overflow-y: auto;",
    reason: "J9: thirteen languages ran off a 960 by 600 window; a list that fits draws as before",
  },
  ".gate-choices": {
    body: "display: grid; gap: var(--space-2); margin: 0; padding: 0; border: 0;",
    reason: "LD: the languages offered when an import asks which one the video is in",
  },
  ".gate-choices label": {
    body: "display: flex; align-items: center; gap: var(--space-2);",
    reason: "LD: one language a line",
  },
  ".lib-resume": {
    body: "display: inline-flex; align-items: center; gap: 4px; color: var(--on-accent-light); font-size: var(--text-xs); font-weight: var(--weight-semibold);",
    reason: "F5: the resume action on the card of an unfinished video",
  },
  ".summary-empty p": {
    body: "margin: var(--space-3) 0;",
    reason: "F5: space around the button that makes a missing summary",
  },
  ".summary-ai-note": {
    body: "position: sticky; bottom: 0; margin: 0; padding: var(--space-2) var(--space-4); background: var(--surface-1); border-top: 1px solid var(--hairline); color: var(--text-faint); font-size: var(--text-xs); line-height: 1.5;",
    reason: "SN: the note under a summary that it is made by AI and may be wrong",
  },
  ".summary button.chapter-time": {
    body: "scroll-margin-bottom: 64px;",
    reason: "SN: a focused chapter time was hidden behind that note",
  },
  ".add-target-list": {
    body: "overflow-y: auto;",
    reason: "J9: as above, for the menu of languages a project can still take",
  },
  ".editor p.editor-error": {
    body: "overflow-wrap: anywhere;",
    reason: "H1: a refused save names a file path, which pushed the time fields and the text box out of the side panel",
  },
  ".field input": {
    body: "text-overflow: ellipsis;",
    reason: "P68: at 960 px the player's path box cut the placeholder in Traditional Chinese, English and Japanese; a text that fits draws as before",
  },
  ":root:lang(zh-Hant) .editor textarea:lang(ja)": {
    body: JAPANESE_TEXT,
    reason: "P68: a Japanese translation in the editor takes the Japanese glyphs; no other translation matches",
  },
  ":root:lang(en) .editor textarea:lang(ja)": {
    body: JAPANESE_TEXT,
    reason: "P68: as above, in an English window",
  },
};

const HANS = ":is(:lang(zh-CN), :lang(zh-SG), :lang(zh-Hans))";
for (const root of [":root:lang(zh-Hant)", ":root:lang(en)"]) {
  const reason = "PL4: a Simplified Chinese subtitle in this window mixed two fonts; only text that declares it matches";
  Object.assign(CSS_ADDED_ALLOWANCE, {
    [root]: { body: CHINESE_STACKS, reason },
    [`${root} [lang]:not(:root)${HANS}`]: { body: "font-family: var(--font-sans-hans);", reason },
    [`${root} .summary-h1${HANS}`]: { body: "font-family: var(--font-sans-hans);", reason },
  });
}

const SCOPES = [":root:lang(ja)", ":root:lang(zh-Hans)"];

describe("the zh-TW and en catalogs", () => {
  const main = JSON.parse(read("main.catalog.fixture.json")) as Record<"zh-TW" | "en", Record<string, string>>;

  it.each(["zh-TW", "en"] as const)("%s holds main's text, entry for entry", (locale) => {
    const now = CATALOGS[locale] as Readonly<Record<string, string>>;
    const allowed = CATALOG_ALLOWANCE[locale];
    const changed = Object.keys({ ...main[locale], ...now }).filter((key) => !(key in allowed) && now[key] !== main[locale][key]);
    expect(changed).toEqual([]);
  });
});

interface Rule {
  context: string;
  selectors: string[];
  body: string;
}

const squash = (text: string) => text.replace(/\s+/g, " ").trim();

/** Top-level commas only, so `:is(:lang(a), :lang(b))` stays one selector. */
function splitList(list: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let start = 0;
  [...list].forEach((c, i) => {
    if (c === "(" || c === "[") depth++;
    if (c === ")" || c === "]") depth--;
    if (c === "," && depth === 0) {
      out.push(list.slice(start, i));
      start = i + 1;
    }
  });
  return [...out, list.slice(start)].map(squash).filter(Boolean);
}

/** Every style rule, with the conditional at-rules around it. A keyframes or font-face block is one rule. */
function parse(source: string): Rule[] {
  const text = source.replace(/\/\*[\s\S]*?\*\//g, "");
  const rules: Rule[] = [];
  const contexts: string[] = [];
  let prelude = "";
  for (let i = 0; i < text.length; i++) {
    const c = text.charAt(i);
    if (c === ";") {
      prelude = "";
    } else if (c === "{") {
      const head = squash(prelude);
      let end = i + 1;
      if (/^@(media|supports|container|layer)\b/.test(head)) {
        contexts.push(head);
      } else {
        let depth = 1;
        while (depth > 0 && end < text.length) {
          const d = text.charAt(end++);
          if (d === "{") depth++;
          if (d === "}") depth--;
        }
        const body = squash(text.slice(i + 1, end - 1));
        rules.push({ context: contexts.join(" > "), selectors: head.startsWith("@") ? [head] : splitList(head), body });
        i = end - 1;
      }
      prelude = "";
    } else if (c === "}") {
      contexts.pop();
      prelude = "";
    } else {
      prelude += c;
    }
  }
  return rules;
}

const key = (rule: Rule, selector: string) => `${rule.context} | ${selector} | ${rule.body}`;
const scoped = (selector: string) => SCOPES.some((scope) => selector === scope || selector.startsWith(`${scope} `) || selector.startsWith(`${scope}:`) || selector.startsWith(`${scope}.`));

/** Findings for the stylesheet `css` against main's: what could change how a zh-TW or English window draws. */
function leaks(css: string, mainCss: string): string[] {
  const now = parse(css);
  const before = parse(mainCss);
  const nowKeys = new Set(now.flatMap((r) => r.selectors.map((s) => key(r, s))));
  const beforeKeys = new Set(before.flatMap((r) => r.selectors.map((s) => key(r, s))));
  const found: string[] = [];
  for (const rule of now) {
    for (const selector of rule.selectors) {
      if (beforeKeys.has(key(rule, selector)) || scoped(selector)) continue;
      if (CSS_ADDED_ALLOWANCE[selector]?.body === rule.body && rule.context === "") continue;
      const replaces = Object.entries(CSS_ALLOWANCE).find(([, a]) => a.replacedBy === selector);
      const original = replaces && before.find((r) => r.selectors.includes(replaces[0]));
      if (original && original.body === rule.body && original.context === rule.context) continue;
      found.push(`added or changed, not scoped to a Japanese or Simplified Chinese window: ${key(rule, selector)}`);
    }
  }
  for (const rule of before) {
    for (const selector of rule.selectors) {
      if (nowKeys.has(key(rule, selector)) || scoped(selector) || selector in CSS_ALLOWANCE) continue;
      found.push(`main's rule is gone or changed: ${key(rule, selector)}`);
    }
  }
  return found;
}

describe("the stylesheet", () => {
  const css = read("../styles.css");
  const mainCss = read("main.styles.fixture.css");

  it("parses into the rules the checks below read", () => {
    expect(parse(mainCss).length).toBeGreaterThan(400);
    expect(parse(css).length).toBeGreaterThan(parse(mainCss).length);
  });

  it("keeps every rule of main, and scopes every rule it adds or rewrites to a Japanese or Simplified Chinese window", () => {
    expect(leaks(css, mainCss)).toEqual([]);
  });

  it("still holds every rule it allows, so a lost fix is not a quiet return to main", () => {
    const now = new Set(parse(css).flatMap((r) => r.selectors.map((s) => key(r, s))));
    const missing = Object.entries(CSS_ADDED_ALLOWANCE).filter(([selector, a]) => !now.has(key({ context: "", selectors: [], body: a.body }, selector)));
    expect(missing.map(([selector]) => selector)).toEqual([]);
  });

  it("reports an unscoped Japanese layout rule", () => {
    const mutated = css.replace(":root:lang(ja) header .seg button,", "header .seg button,");
    expect(mutated).not.toBe(css);
    expect(leaks(mutated, mainCss).join("\n")).toContain("header .seg button");
  });

  it("reports an unscoped Simplified Chinese rule", () => {
    const mutated = css.replace(":root:lang(zh-Hans) .tabs button {", ".tabs button {");
    expect(mutated).not.toBe(css);
    expect(leaks(mutated, mainCss).join("\n")).toContain(".tabs button");
  });

  it("reports a rule of main that changed", () => {
    const mutated = css.replace(".tabs button:hover:not(:disabled) {", ".tabs button:hover:not(:disabled) {\n  margin-left: 1px;");
    expect(mutated).not.toBe(css);
    expect(leaks(mutated, mainCss).length).toBeGreaterThan(0);
  });
});
