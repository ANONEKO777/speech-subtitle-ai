// V3B live check: ask the real model to translate subtitle lines again, in the real window, over CDP only.
// node e2e/retranslate.mjs <projects-dir> <video-dir> <shots-dir> [port]
// The projects folder holds the finished seed of `scripts/make_p26b_seed.py` (Japanese speech; zh-TW, en and ko;
// cue 6 of en and cues 4 and 6 of ko failed), and <video-dir>/talk-demo-ja.mp4 is its video.
// Env: VST_USER_DATA with the Qwen3 model and llama.cpp, WEBVIEW2_USER_DATA_FOLDER (disposable), VST_APP_EXE.
// Lanes: one failed line, undo, every failed line, a line that did not fail from its editor, cancel, restart.
// One llama-server at most runs at any time; the lane counts them while the model works.
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { descendants, launch, powershell, sleep, strayProcesses } from "./lib.mjs";

const [projects, clips, shots, portArg] = process.argv.slice(2);
if (!projects || !clips || !shots) throw new Error("usage: retranslate.mjs <projects> <video-dir> <shots> [port]");
if (!process.env.VST_USER_DATA || !process.env.WEBVIEW2_USER_DATA_FOLDER) throw new Error("set VST_USER_DATA and WEBVIEW2_USER_DATA_FOLDER to disposable folders");
const port = Number(portArg ?? 9332);
mkdirSync(shots, { recursive: true });
const video = join(clips, "talk-demo-ja.mp4");
const results = [];
const note = (lane, ok, detail) => {
  results.push({ lane, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${lane} :: ${detail}`);
};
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
const servers = () => (execFileSync("tasklist", { encoding: "utf8" }).match(/llama-server/gi) ?? []).length;
if (servers() > 0 || /whisper-cli|crispasr/i.test(execFileSync("tasklist", { encoding: "utf8" }))) throw new Error("a model process is running: one at a time");

const env = { VST_UPDATE_URL: "http://127.0.0.1:9/none.json" };
const strays0 = strayProcesses();
let app;
let p;
let shotNo = 0;
const shot = async (name, what) => {
  shotNo += 1;
  const file = join(shots, `V3B-${String(shotNo).padStart(2, "0")}-${name}.png`);
  await p.screenshot({ path: file });
  console.log(`SHOT ${file} :: ${what}`);
  return file;
};
const start = async () => {
  app = await launch({ projects, shots, port, env });
  p = app.page;
  console.log(`app pid ${app.pid}, cold start ${app.coldStartMs} ms`);
  // the backend at Idle priority, so the model server it starts inherits it (one model run at a time, machine stays usable)
  const python = descendants(app.pid).filter((l) => /python/i.test(l)).map((l) => Number(l.split(" ")[0]));
  for (const pid of python) powershell(`(Get-Process -Id ${pid}).PriorityClass = 'Idle'`);
  console.log(`backend at Idle priority: ${python.join(",") || "none found"}`);
  await p.evaluate(() => {
    Object.defineProperty(HTMLMediaElement.prototype, "muted", { configurable: true, get: () => true, set: () => undefined });
  });
  const session = await p.context().newCDPSession(p);
  const { windowId } = await session.send("Browser.getWindowForTarget");
  await session.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "normal", width: 1280, height: 720 } });
  await p.waitForSelector(tid("ready"));
};
const open = async (target) => {
  await p.selectOption(tid("source-lang"), "ja");
  await p.selectOption(tid("target-lang"), target);
  await p.fill(tid("video-path"), video);
  await p.click(tid("import"));
  await until("player", async () => (await p.locator(`${tid("cue-list")} li`).count()) > 0, 60000, 300);
  await p.evaluate(() => document.querySelector("video")?.pause());
  if ((await p.locator(tid("lang-select")).inputValue()) !== target) await p.selectOption(tid("lang-select"), target);
  await until(`${target} shown`, async () => (await p.locator(tid("lang-select")).inputValue()) === target);
  await sleep(500);
};
const rows = () =>
  p.$$eval(`${tid("cue-list")} li`, (lis) =>
    lis.map((li) => ({
      n: li.dataset.testid,
      failed: li.dataset.failed ?? null,
      edited: li.dataset.edited === "true",
      zh: li.querySelector(".zh")?.textContent ?? "",
      missing: li.querySelector(".zh.missing") !== null,
    })),
  );
const row = async (n) => (await rows()).find((r) => r.n === `cue-${n}`);
const foot = () => p.evaluate(() => document.querySelector('[data-testid="side-status"]')?.textContent ?? "");
const seedFolder = () =>
  readdirSync(projects, { withFileTypes: true })
    .filter((d) => d.isDirectory())
    .map((d) => join(projects, d.name))
    .find((d) => existsSync(join(d, "subs.ko.json")));
const onDisk = (lang) => JSON.parse(readFileSync(join(seedFolder(), `subs.${lang}.json`), "utf8")).cues;
const editsOnDisk = (lang) => {
  const path = join(seedFolder(), `edits.${lang}.json`);
  return existsSync(path) ? JSON.parse(readFileSync(path, "utf8")).edited.cues.map((c) => c.id) : [];
};

/** Closes the window; WebView2's helpers can take a few seconds more to exit on a loaded machine, so they get 20 s. */
const close = async () => {
  const closed = await app.closeWindow();
  const alive = (line) => execFileSync("tasklist", ["/FI", `PID eq ${line.split(" ")[0]}`], { encoding: "utf8" }).includes(line.split(" ")[0]);
  let left = closed.leftovers;
  for (let i = 0; i < 40 && left.length > 0; i++) {
    await sleep(500);
    left = left.filter(alive);
  }
  return { ...closed, leftovers: left };
};

/** Runs `act`, saves a screenshot while the request is under way, waits for its end and counts model servers meanwhile. */
const during = async (act, name, what) => {
  let most = 0;
  let idleSeen = null;
  const said = await foot();
  await act();
  await until("progress shown", async () => (await p.locator(tid("retranslate-status")).count()) > 0, 10000, 50);
  const states = new Set();
  let shotTaken = false;
  const end = Date.now() + 600000;
  while ((await p.locator(tid("retranslate-status")).count()) > 0) {
    const state = await p.locator(tid("retranslate-status")).getAttribute("data-state").catch(() => null);
    if (state) states.add(state);
    most = Math.max(most, servers());
    if (!idleSeen) idleSeen = powershell("(Get-Process llama-server -ErrorAction SilentlyContinue | ForEach-Object { $_.PriorityClass }) -join ','") || null;
    if (!shotTaken && state === "running") {
      await shot(name, what);
      shotTaken = true;
    }
    if (Date.now() > end) throw new Error("timeout: the request never ended");
    await sleep(250);
  }
  if (!shotTaken) await shot(name, `${what} (ended before a running state was seen)`);
  console.log(`llama-server priority seen: ${idleSeen ?? "none sampled"}`);
  const message = await until("the message under the list", async () => {
    const now = await foot();
    return now !== said && now.length > 0 ? now : null;
  }, 10000);
  if (/無法|中斷/.test(message)) throw new Error(`the request failed: ${message}`);
  return { most, states: [...states], message };
};

try {
  await start();
  await open("ko");
  const before = await rows();
  const failed = before.filter((r) => r.failed);
  note("the Korean seed opens with its failed lines marked", failed.length === 2 && (await p.locator(tid("retranslate-failed")).count()) === 1, failed.map((r) => `${r.n}:${r.failed}`).join(", "));
  await shot("before", "Korean subtitles of the seed: two failed lines, each with its own button, and the note's button for all of them");

  // one failed line, from its row
  const sixBefore = await row(6);
  const one = await during(() => p.locator(`${tid("cue-6")} ${tid("retranslate-row")}`).click(), "during-one", "the model is translating cue 6 again: progress and cancel above the list, the line dimmed");
  const six = await row(6);
  const message = one.message;
  note("only one llama-server ran while the line was translated", one.most <= 1, `most at once ${one.most}, states ${one.states.join(">")}`);
  note(
    "cue 6 has a Korean line now, marked edited, and is no longer failed",
    sixBefore.missing && !six.missing && six.zh.length > 0 && six.edited && six.failed === null,
    `before "${sixBefore.zh}", after "${six.zh}", foot "${message}"`,
  );
  const disk6 = onDisk("ko").find((c) => c.id === 6);
  note("the new text is in the project's Korean file and its edits", disk6?.zh === six.zh && editsOnDisk("ko").includes(6), `file "${disk6?.zh}", edits ${editsOnDisk("ko").join(",")}`);
  await shot("after-one", "cue 6 translated again into Korean, the pencil mark on it, the message under the list");

  // undo
  await p.evaluate(() => document.activeElement?.blur());
  await p.keyboard.press("Control+Z");
  await until("undone", async () => (await row(6)).missing, 10000);
  const undone = await row(6);
  note("Ctrl+Z puts the empty line back, failed again", undone.missing && undone.failed === "empty" && !undone.edited, `cue 6 "${undone.zh}" failed=${undone.failed}`);
  note("undo reached the file too", (onDisk("ko").find((c) => c.id === 6)?.zh ?? "x") === "" && !editsOnDisk("ko").includes(6), `edits ${editsOnDisk("ko").join(",") || "none"}`);
  const afterUndo = await foot();
  note("the message that offered Ctrl+Z is gone once it was pressed", !/Ctrl\+Z/.test(afterUndo), `foot "${afterUndo}"`);
  await shot("undo", "after Ctrl+Z: cue 6 is empty and failed again");

  // every failed line
  const all = await during(() => p.click(tid("retranslate-failed")), "during-all", "translating both failed Korean lines again");
  const afterAll = await rows();
  note("only one llama-server ran for the two lines", all.most <= 1, `most at once ${all.most}, states ${all.states.join(">")}`);
  note(
    "both failed lines were asked for and the window says what became of each",
    /2 則|1 則/.test(await foot()),
    `${afterAll.filter((r) => r.n === "cue-4" || r.n === "cue-6").map((r) => `${r.n} "${r.zh}" failed=${r.failed} edited=${r.edited}`).join("; ")} :: ${await foot()}`,
  );
  await shot("after-all", "both failed lines handled; the failed note is gone when both passed");

  // a line that did not fail, from its editor, in Traditional Chinese
  await p.selectOption(tid("lang-select"), "zh-TW");
  await until("zh-TW", async () => (await p.locator(tid("lang-select")).inputValue()) === "zh-TW");
  await sleep(500);
  const twoBefore = await row(2);
  await p.locator(`${tid("cue-2")} button`).first().dblclick();
  await p.waitForSelector(tid("retranslate-line"));
  await shot("editor", "the editor of cue 2 (a line that did not fail) with its button that asks the model again");
  const fromEditor = await during(() => p.click(tid("retranslate-line")), "during-editor", "cue 2 asked for again from its editor");
  const twoAfter = await row(2);
  note("a line that did not fail can be asked for again from its editor", fromEditor.most <= 1 && (twoAfter.zh !== twoBefore.zh ? twoAfter.edited : /相同/.test(await foot())), `before "${twoBefore.zh}", after "${twoAfter.zh}", edited ${twoAfter.edited} :: ${await foot()}`);
  await shot("after-editor", "cue 2 in Traditional Chinese after the model translated it again");

  // cancel, on the English failed line
  await p.selectOption(tid("lang-select"), "en");
  await until("en", async () => (await p.locator(tid("lang-select")).inputValue()) === "en");
  await sleep(500);
  const enFoot = await foot();
  note("the message about the other language's lines is gone after the switch", !/Ctrl\+Z/.test(enFoot), `foot "${enFoot}"`);
  const enBefore = onDisk("en");
  await p.locator(`${tid("cue-6")} ${tid("retranslate-row")}`).click();
  await until("progress", async () => (await p.locator(tid("retranslate-status")).count()) > 0, 10000, 50);
  await until("cancel enabled", async () => !(await p.locator(tid("retranslate-cancel")).isDisabled()), 10000, 50);
  await p.click(tid("retranslate-cancel"));
  await shot("cancelling", "cancel pressed while the model starts");
  await until("ended", async () => (await p.locator(tid("retranslate-status")).count()) === 0, 120000, 250);
  const said = await foot();
  note("a cancelled request changes nothing and says so", /取消/.test(said) && JSON.stringify(onDisk("en")) === JSON.stringify(enBefore), said);
  await shot("cancelled", "after the cancel: the English line is still empty and failed");

  // restart
  await p.selectOption(tid("lang-select"), "ko");
  await until("the Korean lines shown", async () => (await p.locator(tid("lang-select")).inputValue()) === "ko" && (await rows()).some((r) => r.edited), 15000);
  const koBeforeRestart = await rows();
  const closed = await close();
  note("closing the window leaves nothing of ours running", closed.leftovers.length === 0, `leftovers ${closed.leftovers.join(",") || "none"}`);
  await start();
  await open("ko");
  const koAfterRestart = await rows();
  const kept = koBeforeRestart.filter((r) => r.edited).map((r) => r.n);
  note(
    "after a restart the lines the model translated again are still there and still marked edited",
    kept.length > 0 && kept.every((n) => koAfterRestart.find((r) => r.n === n)?.edited) && JSON.stringify(koAfterRestart.map((r) => r.zh)) === JSON.stringify(koBeforeRestart.map((r) => r.zh)),
    `edited ${kept.join(",")}`,
  );
  await shot("restart", "the Korean subtitles after closing and opening the app again");
  const srt = join(seedFolder(), "ko.srt");
  if (existsSync(srt)) {
    const text = readFileSync(srt, "utf8");
    const lines = koAfterRestart.filter((r) => r.edited).map((r) => r.zh.split("\n")[0]);
    note("the Korean .srt export carries the new lines", lines.every((l) => text.includes(l)), lines.join(" | "));
  }
} catch (e) {
  note("lane crashed", false, String(e?.stack ?? e));
  await shot("crash", "the window when the lane stopped").catch(() => undefined);
}

const closed = await close();
note("closing the window leaves nothing of ours running", closed.leftovers.length === 0, `leftovers ${closed.leftovers.join(",") || "none"}`);
const strays = strayProcesses(strays0);
note("no stray backend or model process", strays.length === 0, strays.join(",") || "none");
const bad = results.filter((r) => !r.ok);
console.log(`${results.length - bad.length}/${results.length} PASS`);
process.exit(bad.length === 0 ? 0 : 1);
