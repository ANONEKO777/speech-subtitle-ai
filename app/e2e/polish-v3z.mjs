// V3Z live check: the follow-ups of translating lines again, in the real window, over CDP only.
// node e2e/polish-v3z.mjs <projects-dir> <video-dir> <shots-dir> [port]
// The projects folder holds a finished Japanese project with zh-TW only whose cues 2 to 7 failed every attempt and kept
// their Japanese. Make it with VST_USER_DATA set, from the repo root:
//   uv run python -c "import sys, json; sys.path.insert(0, 'scripts'); import make_p26b_seed as m; m.FAILS['zh-TW'] = {1, 2, 3, 4, 5, 6}; //   o = m.Demo.translate; m.Demo.translate = lambda s, a, b: json.dumps({'translations': [{k: ('' if v == 'ブランチ' else v) for k, v in t.items()} //   for t in json.loads(o(s, a, b))['translations']]}, ensure_ascii=False); sys.argv = ['x', OUT, 'talk-demo-ja', 'zh-TW']; m.main()"
// (the reply of a failed cue is made empty, because a reply with kana is mended and passes). <video-dir>/talk-demo-ja.mp4 is its video.
// Env: VST_USER_DATA with the Qwen3 model and llama.cpp, WEBVIEW2_USER_DATA_FOLDER (disposable), VST_APP_EXE.
// Lanes: kept-source lines are failed; a draft is saved before the model is asked; a model that is stopped once some lines are done (3 of the 6 in practice, because the
// stop takes longer than a line) keeps the lines it finished; a lost event stream keeps showing the job, keeps cancel working and reads the lines back once the job ended;
// leaving the screen stops following the job; a read-back that never works says the lines may be saved and stops the spinner.
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { descendants, launch, powershell, sleep, strayProcesses } from "./lib.mjs";

const [projects, clips, shots, portArg] = process.argv.slice(2);
if (!projects || !clips || !shots) throw new Error("usage: polish-v3z.mjs <projects> <video-dir> <shots> [port]");
if (!process.env.VST_USER_DATA || !process.env.WEBVIEW2_USER_DATA_FOLDER) throw new Error("set VST_USER_DATA and WEBVIEW2_USER_DATA_FOLDER to disposable folders");
const port = Number(portArg ?? 9348);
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
const tasks = () => execFileSync("tasklist", { encoding: "utf8" });
if (/llama-server|whisper-cli|crispasr/i.test(tasks())) throw new Error("a model process is running: one at a time");

const strays0 = strayProcesses();
let app;
let p;
let shotNo = 0;
const shot = async (name, what) => {
  shotNo += 1;
  const file = join(shots, `V3Z-${String(shotNo).padStart(2, "0")}-${name}.png`);
  await p.screenshot({ path: file });
  console.log(`SHOT ${file} :: ${what}`);
};
const start = async () => {
  app = await launch({ projects, shots, port, env: { VST_UPDATE_URL: "http://127.0.0.1:9/none.json" } });
  p = app.page;
  console.log(`app pid ${app.pid}, cold start ${app.coldStartMs} ms`);
  const python = descendants(app.pid).filter((l) => /python/i.test(l)).map((l) => Number(l.split(" ")[0]));
  for (const pid of python) powershell(`(Get-Process -Id ${pid}).PriorityClass = 'Idle'`);
  await p.evaluate(() => {
    Object.defineProperty(HTMLMediaElement.prototype, "muted", { configurable: true, get: () => true, set: () => undefined });
  });
  const session = await p.context().newCDPSession(p);
  const { windowId } = await session.send("Browser.getWindowForTarget");
  await session.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "normal", width: 1280, height: 720 } });
  await p.waitForSelector(tid("ready"));
};
const open = async () => {
  await p.selectOption(tid("source-lang"), "ja");
  await p.selectOption(tid("target-lang"), "zh-TW");
  await p.fill(tid("video-path"), video);
  await p.click(tid("import"));
  await until("player", async () => (await p.locator(`${tid("cue-list")} li`).count()) > 0, 60000, 300);
  await p.evaluate(() => document.querySelector("video")?.pause());
  await sleep(500);
};
const rows = () =>
  p.$$eval(`${tid("cue-list")} li`, (lis) =>
    lis.map((li) => ({
      n: li.dataset.testid,
      failed: li.dataset.failed ?? null,
      kind: li.querySelector('[data-testid="failed-mark"]')?.dataset.kind ?? null,
      edited: li.dataset.edited === "true",
      zh: li.querySelector(".zh")?.textContent ?? "",
    })),
  );
const row = async (n) => (await rows()).find((r) => r.n === `cue-${n}`);
const foot = () => p.evaluate(() => document.querySelector('[data-testid="side-status"]')?.textContent ?? "");
const seedFolder = () =>
  readdirSync(projects, { withFileTypes: true })
    .filter((d) => d.isDirectory())
    .map((d) => join(projects, d.name))
    .find((d) => existsSync(join(d, "subs.zh-TW.json")));
const onDisk = () => JSON.parse(readFileSync(join(seedFolder(), "subs.zh-TW.json"), "utf8")).cues;
const editedOnDisk = () => {
  const path = join(seedFolder(), "edits.zh-TW.json");
  return existsSync(path) ? JSON.parse(readFileSync(path, "utf8")).edited.cues : [];
};
const llamaPids = () =>
  descendants(app.pid)
    .filter((l) => /llama-server/i.test(l))
    .map((l) => Number(l.split(" ")[0]));
const idle = async (label) => until(label, async () => (await p.locator(tid("retranslate-status")).count()) === 0, 600000, 250);
const closeApp = async () => {
  const closed = await app.closeWindow();
  const alive = (line) => tasks().includes(line.split(" ")[0]);
  let left = closed.leftovers;
  for (let i = 0; i < 40 && left.length > 0; i++) {
    await sleep(500);
    left = left.filter(alive);
  }
  return left;
};

try {
  await start();
  await open();

  // 3. lines that kept their Japanese after a failed translation are failed
  const before = await rows();
  const kept = before.filter((r) => r.failed);
  const noteText = await p.locator(tid("failed-summary")).textContent().catch(() => "");
  note("the six lines that kept their Japanese are marked failed as source", kept.length === 6 && kept.every((r) => r.kind === "source"), kept.map((r) => `${r.n}:${r.kind}`).join(", "));
  note("the failed note counts them and offers translating them again", /6 則/.test(noteText) && /沿用原文/.test(noteText) && (await p.locator(tid("retranslate-failed")).count()) === 1, noteText);
  await shot("kept-source", "zh-TW subtitles of the seed: three lines kept the Japanese, each marked failed, the note counts them");

  // 4. a draft in the editor is saved before the model is asked
  await p.locator(`${tid("cue-3")} button`).first().dblclick();
  await p.waitForSelector(tid("retranslate-line"));
  await p.fill(tid("edit-text"), "我自己打的草稿");
  await p.click(tid("retranslate-line"));
  await until("the draft on disk", async () => editedOnDisk().some((c) => c.id === 3 && c.zh === "我自己打的草稿"), 15000, 100);
  note("the draft was saved as an edit before the model was asked", true, JSON.stringify(editedOnDisk().find((c) => c.id === 3)));
  await until("progress", async () => (await p.locator(tid("retranslate-status")).count()) > 0, 10000, 50);
  await shot("draft-then-model", "the draft was saved and the model is being asked for cue 3");
  await until("cancel enabled", async () => !(await p.locator(tid("retranslate-cancel")).isDisabled()), 20000, 50);
  await p.click(tid("retranslate-cancel"));
  await idle("cancelled");
  const draftRow = await row(3);
  note("after the cancel the draft stays as the person's edit", draftRow.zh === "我自己打的草稿" && draftRow.edited, `"${draftRow.zh}" edited=${draftRow.edited}`);
  await p.evaluate(() => document.activeElement?.blur());
  await p.keyboard.press("Control+Z");
  await until("undone", async () => (await row(3)).kind === "source", 10000);
  note("Ctrl+Z puts the Japanese back, failed again", (await row(3)).kind === "source" && !editedOnDisk().some((c) => c.id === 3), JSON.stringify(await row(3)));

  // 1. the model dies part-way: the finished lines stay
  await p.click(tid("retranslate-failed"));
  await until("progress", async () => (await p.locator(tid("retranslate-status")).count()) > 0, 10000, 50);
  const server = await until("the model server", async () => llamaPids()[0], 300000, 100);
  const doneCount = async () => Number(await p.locator(tid("retranslate-status")).getAttribute("data-done", { timeout: 1000 }).catch(() => "0"));
  await until("a line done", async () => (await doneCount()) >= 1, 300000, 20);
  execFileSync("taskkill", ["/PID", String(server), "/F"], { encoding: "utf8" });
  console.log(`stopped llama-server pid ${server} (ours: a child of the backend of pid ${app.pid}) with ${await doneCount()} line(s) done`);
  await idle("ended after the model died");
  const partial = await foot();
  const after = await rows();
  const done = after.filter((r) => r.edited);
  const left = after.filter((r) => r.kind === "source");
  note("the lines done before the model died are kept and edited", done.length >= 1 && done.every((r) => r.zh && !/[ぁ-ヿ]/.test(r.zh)), done.map((r) => `${r.n}:${r.zh}`).join(" | "));
  note("the window says how many were not done", /還沒翻譯/.test(partial) && left.length >= 1, `foot "${partial}"; still failed ${left.map((r) => r.n).join(",")}`);
  note("the saved file and edits hold the finished lines", editedOnDisk().length === done.length, `edits ${editedOnDisk().map((c) => c.id).join(",")}`);
  await shot("model-died", "the model was stopped after some lines were done: those lines are kept, the others say they were not done");

  // 2. the event stream is lost while the job runs: the window keeps showing the job, cancel works, and it reads back once the job ended
  await p.evaluate(() => {
    const Real = window.EventSource;
    window.__loseStream = false;
    window.__breakReads = false;
    window.__jobPolls = 0;
    window.EventSource = class Lost extends Real {
      constructor(url) {
        super(url);
        if (window.__loseStream) {
          setTimeout(() => {
            this.close();
            this.onerror?.(new Event("error"));
          }, 1500);
        }
      }
    };
    const real = window.fetch.bind(window);
    window.fetch = (input, init) => {
      const url = typeof input === "string" ? input : (input.url ?? String(input));
      const method = (init?.method ?? input.method ?? "GET").toUpperCase();
      if (method === "GET" && /\/api\/jobs\/[^/?]+$/.test(url)) window.__jobPolls += 1;
      if (method === "GET" && window.__breakReads && /\/subtitles/.test(url)) return Promise.reject(new TypeError("Failed to fetch"));
      return real(input, init);
    };
  });
  const state = () => p.locator(tid("retranslate-status")).getAttribute("data-state", { timeout: 500 }).catch(() => null);
  const live = async () => ["waiting", "running"].includes(await state());
  const askFor = async (n, lose) => {
    await p.evaluate((on) => (window.__loseStream = on), lose);
    await p.locator(`${tid(`cue-${n}`)} button`).first().dblclick();
    await p.waitForSelector(tid("retranslate-line"));
    await p.click(tid("retranslate-line"));
    await until("the request is followed", live, 60000, 100);
    await sleep(400);
    await p.evaluate(() => (window.__loseStream = false));
  };
  const target = (await rows()).find((r) => r.kind === "source");
  const targetId = target.n.replace("cue-", "");
  await p.locator(`${tid(target.n)} ${tid("retranslate-row")}`).scrollIntoViewIfNeeded();
  await p.evaluate(() => (window.__loseStream = true));
  await p.locator(`${tid(target.n)} ${tid("retranslate-row")}`).click();
  await until("the request is followed", live, 60000, 100);
  await sleep(400);
  await p.evaluate(() => (window.__loseStream = false));
  await sleep(2500);
  const lostState = await state();
  const cancelOff = await p.locator(tid("retranslate-cancel")).isDisabled();
  const polls = await p.evaluate(() => window.__jobPolls);
  note("the stream is lost and the window still shows the job as waiting or running, with cancel enabled", ["waiting", "running"].includes(lostState) && !cancelOff && polls > 0, `state ${lostState}, cancel disabled ${cancelOff}, job polls ${polls}`);
  await p.locator(`${tid(target.n)} button`).first().dblclick().catch(() => undefined);
  await sleep(400);
  note("edits are blocked while the job runs", (await p.locator(tid("cue-editor")).count()) === 0, `editors open ${await p.locator(tid("cue-editor")).count()}`);
  await shot("stream-lost", "the stream was lost while the model works: the window still shows the job, cancel is enabled, edits are blocked");
  await idle("settled");
  const lostRow = await row(targetId);
  const text = onDisk().find((c) => String(c.id) === targetId)?.zh;
  note("the retranslated line was read back after the stream was lost", lostRow.zh === text && lostRow.edited && lostRow.zh !== target.zh, `"${lostRow.zh}" file "${text}"`);
  note("the window says the connection was lost and the lines were read again", /重新讀取字幕/.test(await foot()), await foot());
  await p.evaluate(() => document.activeElement?.blur());
  await p.keyboard.press("Control+Z");
  await until("undo after the read-back", async () => (await row(targetId)).kind === "source", 10000);
  note("Ctrl+Z after the read-back puts the Japanese back", !editedOnDisk().some((c) => String(c.id) === targetId), `edits ${editedOnDisk().map((c) => c.id).join(",")}`);
  await shot("after-lost", "after the read-back and Ctrl+Z");

  // 2b. cancel while the stream is lost
  const before2b = JSON.stringify(onDisk());
  await askFor(1, true);
  await sleep(2500);
  const stillLive = await live();
  await p.click(tid("retranslate-cancel"));
  await idle("cancelled while the stream was lost");
  note("cancel works while the stream is lost, and nothing changes", stillLive && JSON.stringify(onDisk()) === before2b, `live before cancel ${stillLive}, foot "${await foot()}"`);
  await shot("cancel-lost", "cancelled while the stream was lost");

  // 3. leaving the screen stops following the job
  await askFor(1, true);
  await until("two polls", async () => (await p.evaluate(() => window.__jobPolls)) >= 2, 60000, 200);
  await p.click(tid("home"));
  await sleep(800);
  const polled0 = await p.evaluate(() => window.__jobPolls);
  await sleep(5000);
  const polled1 = await p.evaluate(() => window.__jobPolls);
  note("leaving the player stops the polling of the job", polled1 - polled0 <= 1, `polls at leaving ${polled0}, 5 s later ${polled1}`);
  await until("the job ends by itself", async () => llamaPids().length === 0, 600000, 500);
  await shot("left-screen", "the player was left while the job ran; the window did not keep polling");

  // 4. the lines cannot be read back: the window says they may be saved, and the spinner stops
  await open();
  const unread = (await rows()).filter((r) => r.kind === "source")[1];
  const unreadId = unread.n.replace("cue-", "");
  await p.evaluate(() => (window.__breakReads = true));
  await p.locator(`${tid(unread.n)} ${tid("retranslate-row")}`).click();
  await until("settling", async () => (await state()) === "settling", 600000, 200);
  await until("given up", async () => /可能已經重新翻譯並存檔/.test(await foot()), 30000, 250);
  const spin = await p.locator(`${tid("retranslate-status")} svg`).evaluate((el) => el.classList.contains("spin"));
  const said = await foot();
  note("when the read-back never works the window says the lines may have been saved and the spinner stops", !spin && !/Failed to fetch|無法重新翻譯/.test(said), `foot "${said}", spinning ${spin}`);
  await shot("read-back-failed", "the read-back failed: no spinner, the note says the lines may have been saved");
  await p.evaluate(() => (window.__breakReads = false));
  await p.reload();
  await p.waitForSelector(tid("ready"));
  await open();
  const reread = await row(unreadId);
  note("opening the video again shows the saved line", reread.edited && reread.zh !== unread.zh && reread.zh === onDisk().find((c) => String(c.id) === unreadId)?.zh, `"${reread.zh}" edited ${reread.edited}`);
  await shot("reopened", "the video opened again shows the saved line");
} catch (e) {
  note("lane crashed", false, String(e?.stack ?? e));
  await shot("crash", "the window when the lane stopped").catch(() => undefined);
}

const leftovers = await closeApp();
note("closing the window leaves nothing of ours running", leftovers.length === 0, `leftovers ${leftovers.join(",") || "none"}`);
const strays = strayProcesses(strays0);
note("no stray backend or model process", strays.length === 0, strays.join(",") || "none");
const bad = results.filter((r) => !r.ok);
console.log(`${results.length - bad.length}/${results.length} PASS`);
process.exit(bad.length === 0 ? 0 : 1);
