// V3P live check of the playlists: make two lists, fill one from the library and one from the batch dialog (and a new
// list from it), reorder by keys and by drag, continue from the saved place, play on to the next video at the end of
// one, restart, a video file gone, a video deleted, and a damaged playlists file. No model runs: every video is a
// finished project whose steps are cached for the stand-in models of the user data folder.
// node e2e/playlist-lanes.mjs <projects-dir> <videos-dir> <user-data> <shots-dir> [port]
// <projects-dir> holds the finished projects of festival-01..03 and lantern-04..05 (scripts/make_p26b_seed.py OUT NAME
// zh-TW, run with the same VST_USER_DATA), and <videos-dir> their videos. Both and <user-data> must be disposable.
import { existsSync, readFileSync, readdirSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { launch, sleep, strayProcesses } from "./lib.mjs";

const [projects, videos, userData, shots, portArg] = process.argv.slice(2);
if (!projects || !videos || !userData || !shots) throw new Error("usage: playlist-lanes.mjs <projects> <videos> <user-data> <shots> [port]");
const port = Number(portArg ?? 9334);
const env = { VST_USER_DATA: userData };
const results = [];
const note = (lane, ok, detail) => {
  results.push({ lane, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${lane} ${detail}`);
};
const strays0 = strayProcesses();
const tid = (id) => `[data-testid="${id}"]`;
const until = async (label, fn, ms = 30000, step = 200) => {
  const end = Date.now() + ms;
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() > end) throw new Error(`timeout: ${label}`);
    await sleep(step);
  }
};
const stored = () => JSON.parse(readFileSync(join(userData, "playlists.json"), "utf8"));
const video = (name) => join(videos, `${name}.mp4`);

let app;
let p;
let session;
let windowId;
async function start() {
  app = await launch({ projects, shots, port, env, ready: "body" });
  p = app.page;
  // the stand-in model files would open the first-run wizard: skip it as a person can
  await p.evaluate(() => localStorage.setItem("vst.wizard.skipped", "1"));
  await p.reload();
  await p.waitForSelector(tid("ready"), { timeout: 30000 });
  session = await p.context().newCDPSession(p);
  ({ windowId } = await session.send("Browser.getWindowForTarget"));
  await resize(1280, 800);
  await p.waitForSelector(tid("library-list"), { timeout: 30000 });
}
async function resize(width, height) {
  await session.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "normal", width, height } });
  await sleep(700);
}
async function shotAt(name, show = null) {
  for (const [w, h] of [
    [1280, 800],
    [960, 640],
  ]) {
    await resize(w, h);
    if (show) await p.locator(tid(show)).first().scrollIntoViewIfNeeded();
    await app.shot(`${name}-${w}.png`);
  }
  await resize(1280, 800);
}
/** The project ids by video name, read from the library. */
async function ids() {
  return p.evaluate(() =>
    Object.fromEntries(
      [...document.querySelectorAll('[data-testid="library-list"] > li')].map((li) => {
        const id = li.querySelector('[data-testid^="lib-play-"]').dataset.testid.replace("lib-play-", "");
        return [li.querySelector(".lib-title").textContent.trim(), id];
      }),
    ),
  );
}
const listId = (name) => stored().playlists.find((l) => l.name === name)?.id;
const rows = () => p.evaluate(() => [...document.querySelectorAll('[data-testid="playlist-entries"] > li')].map((li) => li.dataset.project));
async function home() {
  if ((await p.locator(tid("home")).count()) > 0) await p.click(tid("home"));
  await p.waitForSelector(tid("playlists"));
}
async function openList(name) {
  await home();
  const id = listId(name);
  if ((await p.locator(`${tid("playlist-panel")}[data-list="${id}"]`).count()) === 0) await p.click(tid(`playlist-${id}`));
  await p.waitForSelector(`${tid("playlist-panel")}[data-list="${id}"]`);
}
async function closeList() {
  await home();
  if ((await p.locator(tid("playlist-panel")).count()) > 0) await p.click(tid("playlist-close"));
  await p.waitForSelector(tid("library-list"));
}
async function create(name) {
  await home();
  await p.click(tid("playlist-new"));
  await p.fill(tid("playlist-new-name"), name);
  await p.click(tid("playlist-new-name-submit"));
  await until(`list ${name}`, () => existsSync(join(userData, "playlists.json")) && listId(name));
}
const playing = () => p.evaluate(() => decodeURIComponent(document.querySelector("video")?.src ?? ""));
const clock = () => p.evaluate(() => document.querySelector("video").currentTime);

await start();
const pid = await ids();
note("0 library", Object.keys(pid).length === 5, `${Object.keys(pid).length} videos: ${Object.keys(pid).join(", ")}`);

// 1 two lists, made from the shelf at the top of the library
await create("Festival");
await create("Lanterns");
const names = stored().playlists.map((l) => l.name);
note("1 make two lists", names.join() === "Festival,Lanterns", `playlists.json holds ${JSON.stringify(names)}`);
await p.click(tid("playlist-new"));
await p.fill(tid("playlist-new-name"), " festival ");
const taken = await p.textContent(tid("playlist-new-name-error"));
const blocked = await p.isDisabled(tid("playlist-new-name-submit"));
note("1b a taken name", blocked && taken.length > 0, `"${taken}", submit disabled ${blocked}`);
await p.keyboard.press("Escape");

// 2 from the library: a video's list button, one check box a list
await closeList();
for (const name of ["festival-03", "festival-01", "festival-02"]) {
  await p.click(tid(`lib-playlist-${pid[name]}`));
  await p.waitForSelector(tid("add-to-playlist"));
  if (name === "festival-03") await shotAt("02-add-to-list", "add-to-playlist");
  await p.click(tid(`add-to-playlist-${listId("Festival")}`));
  await until(`${name} in Festival`, () => stored().playlists.find((l) => l.name === "Festival").entries.some((e) => e.project_id === pid[name]));
  await p.click(tid("add-to-playlist-close"));
}
const festival = () => stored().playlists.find((l) => l.name === "Festival").entries.map((e) => e.project_id);
note("2 add from the library", festival().join() === [pid["festival-03"], pid["festival-01"], pid["festival-02"]].join(), `Festival holds ${festival().length} in the order they were added`);

await shotAt("02-library", "playlists");

// 3 from the batch dialog (one file dropped is a single import): two videos into Lanterns, in the order added (05 before 04), two into a new list
const drop = async (paths) => {
  const emit = (event, payload) => p.evaluate(([e, pl]) => window.__TAURI_INTERNALS__.invoke("plugin:event|emit", { event: e, payload: pl }), [event, payload]);
  await emit("tauri://drag-enter", { paths: [], position: { x: 10, y: 10 } });
  await emit("tauri://drag-drop", { paths, position: { x: 10, y: 10 } });
  await p.waitForSelector(tid("add-dialog"));
};
await home();
await drop([video("lantern-05"), video("lantern-04")]);
await p.selectOption(tid("add-playlist"), listId("Lanterns"));
await shotAt("03-batch-after", "add-playlist");
await until("add ready", async () => !(await p.isDisabled(tid("add-submit"))));
await p.click(tid("add-submit"));
await p.waitForSelector(tid("add-dialog"), { state: "detached", timeout: 30000 });
const lanterns = () => stored().playlists.find((l) => l.name === "Lanterns").entries.map((e) => e.project_id);
await until("Lanterns filled by the batch", () => lanterns().length === 2, 120000, 500);
note("3 batch into a list", lanterns().join() === [pid["lantern-05"], pid["lantern-04"]].join(), `Lanterns holds ${lanterns().map((x) => Object.keys(pid).find((k) => pid[k] === x)).join(", ")}`);
await drop([video("festival-02"), video("festival-03")]);
await p.selectOption(tid("add-playlist"), "+new");
await p.fill(tid("add-playlist-name"), "Encore");
await until("add ready", async () => !(await p.isDisabled(tid("add-submit"))));
await p.click(tid("add-submit"));
await p.waitForSelector(tid("add-dialog"), { state: "detached", timeout: 30000 });
await until("Encore filled by the batch", () => stored().playlists.find((l) => l.name === "Encore")?.entries.length === 2, 120000, 500);
note("3b batch into a new list", true, `Encore made by the dialog and holds festival-02 and festival-03`);
await openList("Lanterns");
// the window reads the lists again after the queue has finished a video, which can come just after the list opens
await until("the open list shows its rows", async () => (await rows()).length === lanterns().length, 15000);
const shown = await rows();
note("3c the open list shows them", shown.join() === lanterns().join(), `rows ${shown.length}, the library hides the other sections: ${(await p.locator(tid("library-list")).count()) === 0}`);
await shotAt("03-lanterns", "playlist-panel");

// 4 reorder: arrow keys on a handle, then a drag
await openList("Festival");
await p.focus(tid("pl-grip-1"));
await p.keyboard.press("ArrowDown");
await p.keyboard.press("ArrowDown");
await until("keys reorder", () => festival()[2] === pid["festival-03"]);
const focusAfter = await p.evaluate(() => document.activeElement?.dataset.testid);
const said = await p.textContent(tid("playlist-said"));
note("4 reorder by keys", festival().join() === [pid["festival-01"], pid["festival-02"], pid["festival-03"]].join(), `order 01, 02, 03 saved; focus on ${focusAfter}; said "${said}"`);
await p.dragAndDrop(tid("pl-entry-3"), tid("pl-entry-1"), { targetPosition: { x: 40, y: 4 } });
await until("drag reorder", () => festival()[0] === pid["festival-03"], 5000).catch(() => undefined);
const dragged = festival();
note("4b reorder by drag", dragged[0] === pid["festival-03"], `after a drag of row 3 onto the top of row 1: ${dragged.map((x) => Object.keys(pid).find((k) => pid[k] === x)).join(", ")}`);
if (dragged[0] === pid["festival-03"]) {
  await p.focus(tid("pl-grip-1"));
  await p.keyboard.press("ArrowDown");
  await p.keyboard.press("ArrowDown");
  await until("back to 01, 02, 03", () => festival()[2] === pid["festival-03"]);
}

// 5 continue: open the first video from the list, stop at 0:12, come back, continue
await p.click(tid("pl-play-1"));
await p.waitForSelector(`${tid("cue-list")} li`, { timeout: 30000 });
await p.waitForFunction(() => document.querySelector("video")?.readyState >= 1);
await p.evaluate(() => (document.querySelector("video").currentTime = 11));
await p.click(tid("ctl-play"));
await sleep(1200);
await p.click(tid("ctl-play"));
await sleep(800);
const left = await clock();
note("5 last opened", stored().playlists.find((l) => l.name === "Festival").last === pid["festival-01"], `playlists.json last = festival-01, stopped at ${left.toFixed(1)} s`);
await openList("Festival");
const screenNow = await p.evaluate(() => ({ video: document.querySelectorAll("video").length, cues: document.querySelectorAll('[data-testid="cue-list"]').length }));
// the library is read again when the player has saved where it stopped, a moment after the player closes
await until("the stop in the list", async () => /\d:\d\d/.test(await p.textContent(tid("playlist-last"))), 5000).catch(() => undefined);
const lastLine = await p.textContent(tid("playlist-last"));
const goTitle = await p.getAttribute(tid("playlist-continue"), "title");
await shotAt("05-festival", "playlist-panel");
await p.click(tid("playlist-continue"));
await p.waitForFunction(() => document.querySelector("video")?.readyState >= 1);
await sleep(800);
const resumed = await clock();
note("5b continue", (await playing()).endsWith("festival-01.mp4") && Math.abs(resumed - left) < 1.5 && /\d:\d\d/.test(lastLine) && /\d:\d\d/.test(goTitle), `"${lastLine}", button "${goTitle}", opened festival-01 at ${resumed.toFixed(1)} s; at the list the page had ${JSON.stringify(screenNow)}`);

// 6 at the end of a video opened from the list, the list's next one plays
const hasNext = !(await p.isDisabled(tid("ctl-next")));
const before = await playing();
await p.evaluate(() => {
  const v = document.querySelector("video");
  v.currentTime = v.duration - 0.8;
  return v.play();
});
await until("next video", async () => (await playing()) !== before, 30000);
await p.waitForSelector(`${tid("cue-list")} li`, { timeout: 30000 });
note("6 plays on", (await playing()).endsWith("festival-02.mp4") && stored().playlists.find((l) => l.name === "Festival").last === pid["festival-02"], `next enabled ${hasNext}; after festival-01 ended: ${(await playing()).split(/[\\/]/).pop()}, last = festival-02`);
await shotAt("06-played-on");
await p.evaluate(() => document.querySelector("video").pause());

// 7 restart, with one video file gone
renameSync(video("lantern-04"), video("lantern-04") + ".away");
await app.closeWindow();
await start();
await openList("Festival");
const kept = await rows();
note("7 restart", kept.join() === festival().join() && kept.length === 3, `Festival after restart: ${kept.length} rows in the saved order, continue "${await p.getAttribute(tid("playlist-continue"), "title")}"`);
await openList("Lanterns");
const missing = await p.locator(tid("pl-missing-2")).count();
note("7b a missing file", missing === 1 && (await p.isDisabled(tid("pl-play-2"))), `lantern-04 shows missing (${await p.textContent(tid("pl-entry-2"))})`);
await shotAt("07-missing", "playlist-panel");
renameSync(video("lantern-04") + ".away", video("lantern-04"));

// 8 delete a video from the library: it leaves every list
await closeList();
await p.click(tid(`lib-delete-${pid["festival-02"]}`));
await p.waitForSelector(tid("delete-dialog"));
await until("delete ready", async () => !(await p.isDisabled(tid("delete-dialog-confirm"))));
await p.click(tid("delete-dialog-confirm"));
await until("deleted from lists", () => !stored().playlists.some((l) => l.entries.some((e) => e.project_id === pid["festival-02"])), 30000);
const libAfter = await until("library without it", async () => (Object.keys(await ids()).length === 4 ? 4 : 0), 15000).catch(async () => Object.keys(await ids()).length);
await app.shot("08-deleted.png");
await openList("Festival");
const after = await rows();
note("8 delete a video", after.length === 2 && !after.includes(pid["festival-02"]) && stored().playlists.find((l) => l.name === "Encore").entries.length === 1, `library ${libAfter} videos, Festival ${after.length} rows, Encore keeps festival-03 alone; video file still there ${existsSync(video("festival-02"))}`);

// 9 delete a list: the videos stay
await p.click(tid("playlist-delete"));
await p.click(tid("playlist-delete-dialog-confirm"));
await until("list deleted", () => !listId("Festival"));
await p.waitForSelector(tid("library-list"));
note("9 delete a list", Object.keys(await ids()).length === 4, `Festival gone, the library still has ${Object.keys(await ids()).length} videos`);

// 10 a damaged playlists file is set aside and the library stays
await app.closeWindow();
writeFileSync(join(userData, "playlists.json"), "{ not json");
await start();
const left10 = Object.keys(await ids()).length;
const tiles = await p.locator(`${tid("playlist-list")} > li`).count();
const aside = readdirSync(userData).filter((n) => n.startsWith("playlists.json.damaged-"));
note("10 damaged file", left10 === 4 && tiles === 0 && aside.length === 1, `library ${left10} videos, ${tiles} lists, set aside as ${aside.join()}`);
await app.shot("10-damaged.png");

const out = await app.closeWindow();
const strays = strayProcesses(strays0);
note("11 nothing left", out.leftovers.length === 0 && strays.length === 0, `leftovers ${JSON.stringify(out.leftovers)}, strays ${JSON.stringify(strays)}`);
writeFileSync(join(shots, "results.json"), JSON.stringify(results, null, 2));
process.exit(results.every((r) => r.ok) ? 0 : 1);
