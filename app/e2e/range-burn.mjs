// V4C live check: burn subtitles into a part of the video picked on the zoomable timeline.
// node app/e2e/range-burn.mjs <projects-dir> <shots-dir> <out-dir> [port]
// <projects-dir> holds the two projects `scripts/make_range_seed.py` makes (range-talk.mp4, 4 min, a
// line every 6 s; range-long.mp4, 2 h, 3000 lines). Set VST_USER_DATA and WEBVIEW2_USER_DATA_FOLDER
// to disposable folders. Every action on the picker is a CDP mouse or key event. The window is muted
// (`launch()` passes --mute-audio) and both videos are muted before any play. Exit 1 on a failed check.
import { execFileSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { join } from "node:path";
import { launch, powershell, sleep, strayProcesses, userDataDir } from "./lib.mjs";

const [projects, shots, out, portArg] = process.argv.slice(2);
if (!projects || !shots || !out) throw new Error("usage: range-burn.mjs <projects> <shots> <out-dir> [port]");
mkdirSync(out, { recursive: true });
for (const f of readdirSync(out)) rmSync(join(out, f), { force: true });
const port = Number(portArg ?? process.env.VST_CDP_PORT ?? 9360);
const dirs = readdirSync(projects);
const meta = (d) => JSON.parse(readFileSync(join(projects, d, "project.json"), "utf8"));
const talk = dirs.find((d) => meta(d).video_path.includes("range-talk"));
const long = dirs.find((d) => meta(d).video_path.includes("range-long"));
const portrait = dirs.find((d) => meta(d).video_path.includes("range-portrait"));
const source = meta(talk).video_path;
const results = [];
const note = (lane, ok, detail) => {
  results.push({ lane, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${lane} ${detail}`);
};
const strays0 = strayProcesses();

const userData = userDataDir();
mkdirSync(userData, { recursive: true });
const listFile = join(userData, "output-folders.txt");
if (!(existsSync(listFile) ? readFileSync(listFile, "utf8").split(/\r?\n/) : []).includes(out)) appendFileSync(listFile, out + "\n");

// a disposable user data folder has no models, so the first-run wizard would show: skip it as a person can
const app = await launch({ projects, shots, port, ready: "body" });
const p = app.page;
await p.evaluate((dir) => {
  localStorage.setItem("vst.wizard.skipped", "1");
  localStorage.setItem("vst.settings.v1", JSON.stringify({ ...JSON.parse(localStorage.getItem("vst.settings.v1") ?? "{}"), outputDir: dir }));
  localStorage.removeItem("vst.player.v1");
}, out);
await p.reload();
await p.waitForSelector('[data-testid="ready"]', { timeout: 30000 });
const webviews = powershell(
  `Get-CimInstance Win32_Process -Filter "Name = 'msedgewebview2.exe'" | Where-Object { $_.CommandLine -match 'remote-debugging-port=${port}' -and $_.CommandLine -notmatch '--type=' } | ForEach-Object { if ($_.CommandLine -match '--mute-audio') { 'muted' } else { 'loud' } }`,
).split(/\s+/).filter(Boolean);
// --mute-audio is a switch of the browser process (no --type=), which mutes every page it shows
note("0 window is muted", webviews.length > 0 && webviews.every((w) => w === "muted"), `WebView2 processes on port ${port}: ${JSON.stringify(webviews)}`);
const session = await p.context().newCDPSession(p);
const { windowId } = await session.send("Browser.getWindowForTarget");
const resize = async (width, height = 800) => {
  await session.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "normal", width, height } });
  await sleep(600);
};
await resize(1280);

const shot = (name) => app.shot(name);
const state = () =>
  p.evaluate(() => {
    const n = (id) => document.querySelector(`[data-testid="${id}"]`);
    const box = (el) => el.getBoundingClientRect();
    const line = n("rb-timeline");
    const tl = box(line);
    const edge = (id) => {
      const el = n(id);
      const r = box(el);
      return { ms: Number(el.getAttribute("aria-valuenow")), x: r.width ? r.left + r.width / 2 : null };
    };
    const v = n("rb-video");
    return {
      in: edge("rb-handle-in"),
      out: edge("rb-handle-out"),
      tl: { x: tl.left, y: tl.top, w: tl.width, h: tl.height },
      pps: Number(line.dataset.pxPerSec),
      leftMs: Number(line.dataset.leftMs),
      guideMs: line.dataset.guideMs === undefined ? null : Number(line.dataset.guideMs),
      fields: { in: n("rb-in").value, out: n("rb-out").value, length: n("rb-length").value },
      zoom: Number(n("rb-zoom")?.value),
      window: n("rb-overview-window")?.style.cssText,
      clock: n("rb-clock").textContent,
      note: n("rb-note").textContent,
      said: n("rb-said").textContent,
      video: { t: v.currentTime, paused: v.paused },
      subtitle: n("rb-subtitle").textContent,
      card: box(document.querySelector(".rb-card")).width,
      cardScrolls: document.querySelector(".rb-card").scrollHeight > document.querySelector(".rb-card").clientHeight + 1,
      preview: { w: box(n("rb-video")).width, h: box(n("rb-video")).height },
      exportDisabled: n("rb-export").disabled,
      why: n("rb-note").dataset.error === "true" ? n("rb-note").textContent : null,
      focus: document.activeElement?.dataset?.testid ?? document.activeElement?.tagName,
    };
  });
const pps = (s) => s.pps;
const clockMs = (text) => {
  const [m, rest] = text.split(" / ")[0].split(/:(?=\d+(?:\.\d+)?$)/);
  const [h, mm] = m.includes(":") ? m.split(":").map(Number) : [0, Number(m)];
  return ((h * 60 + mm) * 60 + Number(rest)) * 1000;
};
/** Where the playhead is on the timeline in px from its left edge. */
const headX = (s) => ((clockMs(s.clock) - s.leftMs) / 1000) * s.pps;
/** The screen x of a time on the timeline. */
const xOf = (s, ms) => s.tl.x + ((ms - s.leftMs) / 1000) * s.pps;
const trackY = (s) => s.tl.y + 26 + 26;
async function drag(fromX, toX, y, { alt = false, during } = {}) {
  await p.mouse.move(fromX, y);
  if (alt) await p.keyboard.down("Alt");
  await p.mouse.down();
  for (let i = 1; i <= 12; i++) await p.mouse.move(fromX + ((toX - fromX) * i) / 12, y);
  if (during) await during();
  await p.mouse.up();
  if (alt) await p.keyboard.up("Alt");
  await sleep(150);
}
async function typeInto(id, text) {
  await p.click(`[data-testid="${id}"]`, { clickCount: 3 });
  await p.keyboard.type(text);
  await p.keyboard.press("Enter");
  await sleep(150);
}
async function openPicker(id) {
  await p.click('[data-testid="home"]').catch(() => undefined);
  await p.waitForSelector('[data-testid="library-list"]');
  await p.click(`[data-testid="lib-play-${id}"]`);
  await p.waitForSelector('[data-testid="cue-list"] li', { timeout: 30000 });
  await p.waitForFunction(() => document.querySelector('[data-testid="video"]')?.readyState >= 1);
  await p.evaluate(() => (document.querySelector('[data-testid="video"]').muted = true));
}
const state_player_focus = () => p.evaluate(() => document.activeElement?.dataset?.testid ?? document.activeElement?.tagName);
async function openRange() {
  await p.click('[data-testid="export-menu"]');
  await p.click('[data-testid="export-burn-range"]');
  await p.waitForSelector('[data-testid="range-burn"]');
  await p.waitForFunction(() => document.querySelector('[data-testid="rb-video"]')?.readyState >= 2);
  await p.evaluate(() => (document.querySelector('[data-testid="rb-video"]').muted = true));
  await sleep(400);
}

// 1 the picker opens on 30 s from where the player was
await openPicker(talk);
await p.locator('[data-testid="video"]').click();
await p.keyboard.press("k");
await p.keyboard.press("2");
await sleep(500);
const playerAt = await p.evaluate(() => document.querySelector('[data-testid="video"]').currentTime);
await openRange();
let s = await state();
await shot("01-opened.png");
note("1 prefilled", Math.abs(s.in.ms - playerAt * 1000) < 2 && s.out.ms - s.in.ms === 30000 && s.fields.length === "0:30.000", `player at ${playerAt.toFixed(3)} s, range ${s.fields.in} to ${s.fields.out} (${s.fields.length}), note "${s.note}"`);

// 2 the dialog keeps its keys: the player behind does not move
const behind = await p.evaluate(() => document.querySelector('[data-testid="video"]').currentTime);
await p.keyboard.press("ArrowRight");
await p.keyboard.press("ArrowRight");
s = await state();
const behindAfter = await p.evaluate(() => document.querySelector('[data-testid="video"]').currentTime);
note("2 keys stay in the picker", behindAfter === behind && s.clock.startsWith("0:50.000"), `player behind ${behind} -> ${behindAfter}, picker playhead ${s.clock}`);

// 3 zoom: Ctrl+wheel at the pointer, the keys, fit, zoom to range
const z0 = pps(s);
const anchorX = xOf(s, s.in.ms) + 40;
const anchorMs = s.leftMs + ((anchorX - s.tl.x) / z0) * 1000;
await p.mouse.move(anchorX, trackY(s));
await p.keyboard.down("Control");
for (let i = 0; i < 4; i++) await p.mouse.wheel(0, -200);
await p.keyboard.up("Control");
await sleep(200);
s = await state();
const z1 = pps(s);
const anchorAfter = s.leftMs + ((anchorX - s.tl.x) / z1) * 1000;
await shot("02-zoomed-in.png");
note("3 ctrl+wheel zooms around the pointer", z1 > z0 * 3 && Math.abs(anchorAfter - anchorMs) < 2000 / z1 + 5, `${z0.toFixed(1)} -> ${z1.toFixed(1)} px/s, time under the pointer ${anchorMs.toFixed(0)} -> ${anchorAfter.toFixed(0)} ms, slider ${s.zoom}`);
await p.keyboard.press("Backslash");
await sleep(200);
s = await state();
await shot("03-fit.png");
const fitPps = pps(s);
note("3 fit shows the whole video", Math.abs(fitPps - s.tl.w / 240) < 0.2 && s.zoom === 0 && /left: 0%/.test(s.window) && /width: 100%/.test(s.window), `${fitPps.toFixed(2)} px/s for a ${s.tl.w.toFixed(0)} px timeline, overview window "${s.window}"`);
await p.keyboard.press("Equal");
await p.keyboard.press("Equal");
s = await state();
note("3 + zooms in", Math.abs(pps(s) / fitPps - 1.6 * 1.6) < 0.05, `${fitPps.toFixed(2)} -> ${pps(s).toFixed(2)} px/s`);
await p.click('[data-testid="rb-zoom-range"]');
await sleep(200);
s = await state();
note("3 zoom to range", Math.abs(s.out.x - s.in.x - s.tl.w * 0.8) < 3, `the range takes ${(s.out.x - s.in.x).toFixed(0)} of ${s.tl.w.toFixed(0)} px`);

// 4 drag the start edge 120 px right, with snapping off
await p.click('[data-testid="rb-snap"]');
const before4 = s;
await drag(s.in.x, s.in.x + 120, trackY(s));
s = await state();
await shot("04-handle-drag.png");
const moved4 = s.in.ms - before4.in.ms;
note("4 handle drag", Math.abs(moved4 - (120 / pps(before4)) * 1000) < 1000 / pps(before4) + 1 && s.out.ms === before4.out.ms, `start ${before4.in.ms} -> ${s.in.ms} ms (+${moved4} for 120 px at ${pps(before4).toFixed(1)} px/s), end kept ${s.out.ms}`);
await p.click('[data-testid="rb-snap"]');

// 5 snap the end to a line edge on screen with a guide, then Alt places it freely
const cueEdge = Math.floor((s.out.ms - 4800) / 6000) * 6000 + 4500;
const edgeX = xOf(s, cueEdge);
let guide = null;
await drag(s.out.x, edgeX + 5, trackY(s), {
  during: async () => {
    await shot("05-snap-guide.png");
    const held = await state();
    guide = await p.evaluate((guideMs) => {
      if (guideMs === null) return null;
      const c = document.querySelector(".rb-canvas");
      const ctx = c.getContext("2d");
      const data = ctx.getImageData(0, 0, c.width, 4).data;
      for (let x = 0; x < c.width; x++) if (data[x * 4] < 120 && data[x * 4 + 1] > 180 && data[x * 4 + 2] > 120) return x / (window.devicePixelRatio || 1);
      return null;
    }, held.guideMs);
  },
});
s = await state();
note("5 snap guide", s.out.ms === cueEdge && guide !== null && Math.abs(s.tl.x + guide - edgeX) < 2, `released 5 px past the line end ${cueEdge} ms: end ${s.out.ms} ms, green guide at ${guide === null ? "none" : (s.tl.x + guide).toFixed(1)} px (edge ${edgeX.toFixed(1)})`);
await drag(s.out.x, edgeX + 5, trackY(s), { alt: true });
s = await state();
note("5 alt drags freely", s.out.ms !== cueEdge && Math.abs(s.out.ms - cueEdge - (5 / pps(s)) * 1000) < 1000 / pps(s) + 2, `with Alt the end landed at ${s.out.ms} ms, ${s.out.ms - cueEdge} ms past the line end`);

// 6 move the whole range by its body
const before6 = s;
const mid = (s.in.x + s.out.x) / 2;
await p.click('[data-testid="rb-snap"]');
await drag(mid, mid - 150, trackY(s));
await p.click('[data-testid="rb-snap"]');
s = await state();
await shot("06-range-move.png");
note("6 range move", s.out.ms - s.in.ms === before6.out.ms - before6.in.ms && s.in.ms < before6.in.ms, `range ${before6.in.ms}-${before6.out.ms} -> ${s.in.ms}-${s.out.ms}, length kept ${s.out.ms - s.in.ms} ms`);

// 7 typed times, a refusal, and the result
await typeInto("rb-in", "1:02.500");
await typeInto("rb-length", "0:23.5");
s = await state();
const typed = s.in.ms === 62500 && s.out.ms === 86000;
await typeInto("rb-out", "1:00");
const refused = await state();
await shot("07-fields-refused.png");
await typeInto("rb-out", "1:26.000");
s = await state();
await shot("07-fields.png");
note("7 numeric fields", typed && refused.note.length > 0 && refused.out.ms === 86000 && s.out.ms === 86000, `typed 1:02.500 and length 0:23.5 -> ${s.fields.in} to ${s.fields.out}; an end of 1:00 said "${refused.note}" and kept the range; note now "${s.note}"`);

// 8 the preview plays the range with the subtitle on the picture and stops at its end
await p.click('[data-testid="rb-play-range"]');
await sleep(1200);
s = await state();
await shot("08-preview-playing.png");
const playing = s;
await p.waitForFunction(() => document.querySelector('[data-testid="rb-video"]').paused, null, { timeout: 40000 });
s = await state();
note("8 play range", !playing.video.paused && playing.video.t > 62.5 && playing.video.t < 65 && /第 11 句/.test(playing.subtitle) && s.video.paused && Math.abs(s.video.t - 86) < 0.05, `at ${playing.video.t.toFixed(2)} s it showed "${playing.subtitle}", stopped at ${s.video.t.toFixed(3)} s`);

// 9 export the range: progress inside the picker, then the finished toast with the folder button
const range = { start: s.in.ms / 1000, end: s.out.ms / 1000 };
await p.click('[data-testid="rb-export"]');
await p.waitForSelector('[data-testid="range-burn"] [data-testid="burn-progress"]');
const doubled = await p.evaluate(() => document.querySelector('[data-testid="rb-export"]').disabled);
await shot("09-export-progress.png");
await p.waitForSelector('[data-testid="range-burn"] [data-testid="toast-text"]', { timeout: 120000 });
const toast = await p.textContent('[data-testid="toast-text"]');
await shot("10-finished.png");
const files = readdirSync(out).filter((f) => f.endsWith(".mp4"));
note("9 export", doubled && files.length === 1 && toast.includes(files[0] ?? "?"), `export disabled while it ran: ${doubled}; file ${files[0]}; toast "${toast}"`);
const file = join(out, files[0] ?? "");
const probe = (entries, stream) => execFileSync("ffprobe", ["-v", "error", "-select_streams", stream, "-show_entries", entries, "-of", "csv=p=0", file], { encoding: "utf8" }).trim();
const length = Number(probe("stream=duration", "v:0"));
const audio = probe("stream=codec_type", "a:0");
note("9 file length and sound", Math.abs(length - (range.end - range.start)) <= 0.04 && audio === "audio", `video stream ${length} s for a ${(range.end - range.start).toFixed(3)} s range, audio "${audio}"`);
const band = (path, at) =>
  execFileSync("ffmpeg", ["-v", "error", "-ss", at.toFixed(3), "-i", path, "-frames:v", "1", "-vf", "crop=iw:ih/4:0:ih*3/4,format=gray", "-f", "rawvideo", "-"]);
const apart = (a, b) => a.reduce((sum, x, i) => sum + Math.abs(x - b[i]), 0) / a.length;
const frames = {};
for (const [name, at] of [["start", 0.5], ["gap", 2.5], ["end", length - 0.5]]) {
  execFileSync("ffmpeg", ["-v", "error", "-y", "-ss", at.toFixed(3), "-i", file, "-frames:v", "1", "-update", "1", join(shots, `11-frame-${name}.png`)]);
  frames[name] = apart(band(file, at), band(source, range.start + at));
}
note("9 subtitle in the frames", frames.start > 4 * frames.gap && frames.end > 4 * frames.gap, `subtitle band against the plain source: start ${frames.start.toFixed(2)}, gap ${frames.gap.toFixed(2)}, end ${frames.end.toFixed(2)} (11-frame-*.png show 第 11 句 and 第 15 句)`);

// 9 the toast's folder button unmounts with the toast; the focus must stay in the dialog, and Escape must still work from there
const folderLog = join(shots, "open-folder.log");
await p.click('[data-testid="range-burn"] [data-testid="toast-action"]');
await sleep(300);
const afterAction = await p.evaluate(() => ({ inside: document.querySelector('[data-testid="range-burn"]').contains(document.activeElement), tag: document.activeElement?.dataset?.testid ?? document.activeElement?.tagName, toast: !!document.querySelector('[data-testid="toast"]') }));
const opened = existsSync(folderLog) ? readFileSync(folderLog, "utf8") : "";
await p.keyboard.press("Escape");
const closed = await p.waitForSelector('[data-testid="range-burn"]', { state: "detached", timeout: 3000 }).then(() => true, () => false);
note("9 focus after Open folder", afterAction.inside && !afterAction.toast && opened.includes(out) && closed, `focus on ${afterAction.tag}, inside the dialog: ${afterAction.inside}, toast gone: ${!afterAction.toast}, Escape closed it: ${closed}; the seam logged "${opened.trim()}"`);
if (closed) await openRange();

// 10 the dialog at 960 px
await resize(960, 720);
s = await state();
await shot("12-dialog-960.png");
const overflow = await p.evaluate(() => {
  const card = document.querySelector(".rb-card");
  return card.scrollWidth > card.clientWidth;
});
note("10 960 px", !overflow && s.tl.w > 600, `card ${s.card.toFixed(0)} px, timeline ${s.tl.w.toFixed(0)} px, sideways overflow ${overflow}`);
await resize(1280);

// 11 closing during an export keeps it running and shown in the player; cancel there
await p.click('[data-testid="rb-play-range"]');
await p.keyboard.press("Space");
await typeInto("rb-in", "0:00");
await typeInto("rb-out", "3:59");
await p.click('[data-testid="rb-export"]');
await p.waitForSelector('[data-testid="range-burn"] [data-testid="burn-progress"]');
await p.keyboard.press("Escape");
await p.waitForSelector('[data-testid="range-burn"]', { state: "detached" });
const outside = await p.isVisible('[data-testid="stage"] [data-testid="burn-progress"]');
await shot("13-closed-while-exporting.png");
await p.click('[data-testid="burn-cancel"]');
await p.waitForFunction(() => !document.querySelector('[data-testid="burn-progress"]'), null, { timeout: 15000 });
const cancelled = await p.textContent('[data-testid="toast-text"]');
await sleep(800);
const left = readdirSync(out).filter((f) => f.endsWith(".mp4"));
note("11 close keeps the export", outside && left.length === 1 && /取消/.test(cancelled), `progress shown in the player after Escape: ${outside}; cancel said "${cancelled}"; files ${JSON.stringify(left)}`);

// 12 the player's own keys and the 30 s choice still work after the picker
await p.locator('[data-testid="video"]').click();
await p.keyboard.press("k");
const t0 = await p.evaluate(() => document.querySelector('[data-testid="video"]').currentTime);
await p.keyboard.press("ArrowRight");
await sleep(300);
const t1 = await p.evaluate(() => document.querySelector('[data-testid="video"]').currentTime);
await p.click('[data-testid="export-menu"]');
const clip = await p.isEnabled('[data-testid="export-burn-clip"]');
await p.keyboard.press("Escape");
note("12 player keys after the picker", Math.abs(t1 - t0 - 5) < 0.6 && clip, `→ moved the player ${(t1 - t0).toFixed(2)} s, the 30 s choice enabled: ${clip}`);

// 14 a message of the player does not show inside the picker, and the keys that move the playhead keep it on screen
await openPicker(talk);
const resumeToast = await p.isVisible('[data-testid="toast"]');
await openRange();
const toastInside = await p.locator('[data-testid="range-burn"] [data-testid="toast"]').count();
s = await state();
await shot("14-opened-after-resume.png");
note("14 no player toast in the picker", toastInside === 0, `the player showed its resume message before opening: ${resumeToast}; messages inside the picker: ${toastInside}`);
await p.click('[data-testid="rb-zoom-range"]');
await p.keyboard.press("Equal");
await p.keyboard.press("Equal");
s = await state();
const keys = [
  ...Array(6).fill("Shift+ArrowRight"),
  ...Array(3).fill("ArrowRight"),
  "End",
  ...Array(5).fill("Shift+ArrowRight"),
  "Home",
  ...Array(5).fill("Shift+ArrowLeft"),
  ...Array(3).fill("Period"),
  ...Array(3).fill("Comma"),
  ...Array(20).fill("Shift+ArrowRight"),
  "Home",
  ...Array(30).fill("Shift+ArrowLeft"),
  ...Array(2).fill("ArrowLeft"),
];
let off = 0;
let margin = Infinity;
let shotAt = null;
let first = null;
for (const [i, key] of keys.entries()) {
  await p.keyboard.press(key);
  s = await state();
  const x = headX(s);
  if (first === null) first = { x, left: s.leftMs };
  if (x < 0 || x > s.tl.w) off++;
  margin = Math.min(margin, x, s.tl.w - x);
  if (i === 5) {
    shotAt = `after 6 x Shift+Right the playhead is at ${x.toFixed(0)} px of ${s.tl.w.toFixed(0)}`;
    await shot("15-keys-playhead.png");
  }
}
note("14 keys keep the playhead on screen", off === 0 && margin >= 0, `${keys.length} key presses (arrows, Shift+arrows, , . Home End); presses with the playhead off the timeline: ${off}; least distance to an edge ${margin.toFixed(1)} px; ${shotAt}; the first press moved it to ${first.x.toFixed(0)} px`);

// 15 a wrong typed time blocks the export and says why in the note, which the button points to; a right one frees it
await typeInto("rb-out", "abc");
s = await state();
await shot("16-wrong-time.png");
const countBefore = readdirSync(out).filter((f) => f.endsWith(".mp4")).length;
if (s.exportDisabled) {
  const b = await p.locator('[data-testid="rb-export"]').boundingBox();
  await p.mouse.click(b.x + b.width / 2, b.y + b.height / 2);
  await sleep(700);
}
const started = (await p.locator('[data-testid="burn-progress"]').count()) > 0;
note("15 wrong time blocks the export", s.exportDisabled && s.why !== null && !started, `export disabled: ${s.exportDisabled}; reason in the note: "${s.why}"; note "${s.note}"; a click on it started an export: ${started}`);
await typeInto("rb-out", "1:00");
s = await state();
note("15 a right time frees it", !s.exportDisabled && s.why === null, `end typed 1:00 -> range ${s.fields.in} to ${s.fields.out}, export disabled: ${s.exportDisabled}`);

// 16 closing the picker returns the focus to the export button; with the focus in a time field the first Escape only leaves the field
const inField = await p.evaluate(() => document.activeElement?.dataset?.testid);
await p.keyboard.press("Escape");
await sleep(150);
const stayed = await p.locator('[data-testid="range-burn"]').count();
const focusLeft = await state_player_focus();
note("16 first Escape leaves the field", inField === "rb-out" && stayed === 1 && focusLeft !== "rb-out", `focus was ${inField}, after Escape the dialog is ${stayed ? "still open" : "closed"} and the focus is ${focusLeft}`);
const focusAfter = [];
for (const how of ["Escape", "close"]) {
  if (how === "close") await openRange();
  if (how === "Escape") await p.keyboard.press("Escape");
  else await p.click('[data-testid="rb-close"]');
  await p.waitForSelector('[data-testid="range-burn"]', { state: "detached" });
  focusAfter.push(`${how}: ${(await state_player_focus())}`);
}
note("16 focus after closing", focusAfter.every((f) => f.endsWith("export-menu")), focusAfter.join("; "));

// 17 the 30 s clip a moment before the end of the video still makes a clip
const before17 = new Set(readdirSync(out).filter((f) => f.endsWith(".mp4")));
await p.evaluate(() => {
  const v = document.querySelector('[data-testid="video"]');
  v.pause();
  v.muted = true;
  v.currentTime = v.duration - 0.4;
});
await sleep(500);
const from17 = await p.evaluate(() => document.querySelector('[data-testid="video"]').currentTime);
await p.click('[data-testid="export-menu"]');
await p.click('[data-testid="export-burn-clip"]');
// the finished toast, or the card when the backend refused the part
await p.waitForFunction(
  () => document.querySelector('[data-testid="toast-text"]')?.textContent?.includes(".mp4") || (document.querySelector('[data-testid="burn-progress"]') && !document.querySelector('[data-testid="burn-percent"]')),
  null,
  { timeout: 120000 },
);
const card17 = await p.locator('[data-testid="burn-progress"]').count();
const toast17 = card17 ? await p.textContent('[data-testid="burn-progress"]') : await p.textContent('[data-testid="toast-text"]');
const made = readdirSync(out).filter((f) => f.endsWith(".mp4") && !before17.has(f));
await shot("17-clip-near-end.png");
const length17 = made.length ? Number(execFileSync("ffprobe", ["-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "csv=p=0", join(out, made[0])], { encoding: "utf8" }).trim()) : null;
note("17 30 s clip at the end", made.length === 1 && Math.abs(length17 - 30) <= 0.1, `from ${from17.toFixed(2)} s of a 240 s video: files ${JSON.stringify(made)}, video stream ${length17} s; toast "${toast17}"`);

// 18 the preview is as large as the free height allows, in the shape of the picture
await openPicker(portrait);
await openRange();
s = await state();
await shot("18-portrait-preview.png");
const sub = await p.evaluate(() => {
  const v = document.querySelector('[data-testid="rb-video"]').getBoundingClientRect();
  const t = document.querySelector('[data-testid="rb-subtitle"]').getBoundingClientRect();
  return { inside: t.left >= v.left - 1 && t.right <= v.right + 1 && t.bottom <= v.bottom + 1, v: [v.width, v.height].map(Math.round) };
});
note("18 portrait preview", s.preview.h > 200 && s.preview.w < s.preview.h && sub.inside && !s.cardScrolls, `window 1280x800: portrait preview ${Math.round(s.preview.w)}x${Math.round(s.preview.h)} px, subtitle box inside the picture: ${sub.inside}, dialog scrolls: ${s.cardScrolls}`);
await p.keyboard.press("Escape");
await openPicker(talk);
await openRange();
s = await state();
await shot("19-landscape-preview.png");
note("18 landscape preview", s.preview.h >= 250, `window 1280x800: preview ${Math.round(s.preview.w)}x${Math.round(s.preview.h)} px, dialog scrolls: ${s.cardScrolls}`);
await p.keyboard.press("Escape");

// 13 frame times of the timeline with 3000 lines on a 2 h video
await openPicker(long);
const lines = await p.locator('[data-testid="cue-list"] > li').count();
await openRange();
await p.keyboard.press("Backslash");
s = await state();
await shot("20-long-fit.png");
const seen = await p.evaluate(() => {
  const c = document.querySelector(".rb-canvas");
  const dpr = window.devicePixelRatio || 1;
  const ctx = c.getContext("2d");
  const px = (x, y) => [...ctx.getImageData(Math.round(x * dpr), Math.round(y * dpr), 1, 1).data.slice(0, 3)];
  const light = (rgb) => {
    const [r, g, b] = rgb.map((v) => (v / 255) ** 2.2);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (a, b) => {
    const [hi, lo] = [light(a), light(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };
  // the track above the blocks (y 30) against the blocks (y 52), outside the range (x 600) and inside it (x 2 to 3)
  const out = ratio(px(600, 52), px(600, 30));
  const inside = ratio(px(2, 52), px(2, 30));
  const band = [];
  for (let x = 40; x < 960; x += 40) band.push(light(px(x, 52)) > light(px(x, 30)) * 2);
  // amber (the edges of the range) in the rows of the ruler labels over the first 60 px
  let marks = 0;
  for (let x = 0; x < 60; x++)
    for (let y = 4; y < 17; y++) {
      const [r, g, b] = px(x, y);
      if (r > 200 && g > 150 && b < 120) marks++;
    }
  return { out: +out.toFixed(2), inside: +inside.toFixed(2), band: band.every(Boolean), marks };
});
note("13 cue blocks at fit", seen.out >= 3 && seen.band && seen.marks === 0, `2 h video, 3000 lines, whole video on screen: block against track contrast ${seen.out}:1 outside the range and ${seen.inside}:1 inside it; every sampled column shows a block: ${seen.band}; amber pixels over the first ruler label: ${seen.marks}`);
const idle = await p.evaluate(
  () =>
    new Promise((done) => {
      const seen = [];
      let last = performance.now();
      const loop = (now) => {
        seen.push(now - last);
        last = now;
        if (seen.length < 60) requestAnimationFrame(loop);
        else done(seen.slice(2).sort((a, b) => a - b)[Math.floor(seen.length / 2)]);
      };
      requestAnimationFrame(loop);
    }),
);
await p.evaluate(() => {
  window.__frames = [];
  window.__long = 0;
  new PerformanceObserver((list) => (window.__long += list.getEntries().length)).observe({ type: "longtask" });
  let last = performance.now();
  const loop = (now) => {
    window.__frames.push(now - last);
    last = now;
    if (!window.__stopFrames) requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
});
await p.mouse.move(s.tl.x + s.tl.w / 2, trackY(s));
await p.keyboard.down("Control");
for (let i = 0; i < 30; i++) {
  await p.mouse.wheel(0, -120);
  await sleep(16);
}
await p.keyboard.up("Control");
await shot("15-long-zoomed.png");
for (let i = 0; i < 40; i++) {
  await p.mouse.wheel(0, 200);
  await sleep(16);
}
await p.keyboard.down("Control");
for (let i = 0; i < 30; i++) {
  await p.mouse.wheel(0, 150);
  await sleep(16);
}
await p.keyboard.up("Control");
const { times, long: longTasks } = await p.evaluate(() => {
  window.__stopFrames = true;
  return { times: window.__frames.slice(2), long: window.__long };
});
const sorted = [...times].sort((a, b) => a - b);
const at = (q) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
note("13 frame times", at(0.95) <= idle * 1.1 + 1 && longTasks === 0 && lines >= 3000, `${lines} lines; idle window frame ${idle.toFixed(1)} ms; ${longTasks} tasks over 50 ms; ${times.length} frames while zooming and scrolling: median ${at(0.5).toFixed(1)} ms, p95 ${at(0.95).toFixed(1)} ms, max ${sorted.at(-1).toFixed(1)} ms, over 33 ms ${times.filter((x) => x > 33.4).length}`);
await p.keyboard.press("Escape");

const info = await app.closeWindow();
note("shutdown", info.leftovers.length === 0 && strayProcesses(strays0).length === 0, `leftovers ${JSON.stringify(info.leftovers)}`);
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} PASS`);
process.exit(failed.length ? 1 : 0);
