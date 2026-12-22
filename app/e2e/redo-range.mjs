// Live check: recognize a chosen part of the video again, opened from the row of a hole in the subtitle list or the button under it.
// node app/e2e/redo-range.mjs <projects-dir> <shots-dir> [port]
// <projects-dir> is a disposable copy of the projects `scripts/make_range_seed.py` makes. The lane
// removes lines 11 to 25 of range-talk.mp4 (a line every 6 s, silent sound track) in every subs file
// of that copy, so the subtitles have one hole from 0:58.500 to 2:30.500. Set VST_USER_DATA and
// WEBVIEW2_USER_DATA_FOLDER to disposable folders; the lane skips the first-run wizard.
// REDO_MOCK=1 answers the three redo-range routes and the job's event stream in the page, for a build
// whose backend has no redo-range yet; the report says which backend answered. Every action goes over
// CDP, the window is muted (`launch()` passes --mute-audio) and both videos are muted before any play.
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { launch, powershell, sleep, strayProcesses } from "./lib.mjs";

const [projects, shots, portArg] = process.argv.slice(2);
if (!projects || !shots) throw new Error("usage: redo-range.mjs <projects> <shots> [port]");
const port = Number(portArg ?? process.env.VST_CDP_PORT ?? 9370);
const mock = process.env.REDO_MOCK === "1";
const meta = (d) => JSON.parse(readFileSync(join(projects, d, "project.json"), "utf8"));
const talk = readdirSync(projects).find((d) => meta(d).video_path.includes("range-talk"));
if (!talk) throw new Error("no range-talk project in the projects folder");
const portrait = readdirSync(projects).find((d) => meta(d).video_path.includes("range-portrait"));
if (!portrait) throw new Error("no range-portrait project in the projects folder");
const HOLE = { startMs: 58_500, endMs: 150_500 };

for (const file of readdirSync(join(projects, talk)).filter((f) => /^subs\..+\.json$/.test(f))) {
  const path = join(projects, talk, file);
  const doc = JSON.parse(readFileSync(path, "utf8"));
  doc.cues = doc.cues.filter((c) => c.end_ms <= HOLE.startMs || c.start_ms >= HOLE.endMs).map((c, id) => ({ ...c, id }));
  writeFileSync(path, JSON.stringify(doc, null, 2));
}
const subsBefore = () => readFileSync(join(projects, talk, `subs.${meta(talk).source_lang ?? "en"}.json`), "utf8");

const results = [];
const note = (lane, ok, detail) => {
  results.push({ lane, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${lane} ${detail}`);
};
const strays0 = strayProcesses();

const app = await launch({ projects, shots, port, ready: "body" });
const p = app.page;
await p.evaluate(() => {
  localStorage.setItem("vst.wizard.skipped", "1");
  localStorage.removeItem("vst.player.v1");
});
await p.reload();
await p.waitForSelector('[data-testid="ready"]', { timeout: 30000 });
const webviews = powershell(
  `Get-CimInstance Win32_Process -Filter "Name = 'msedgewebview2.exe'" | Where-Object { $_.CommandLine -match 'remote-debugging-port=${port}' -and $_.CommandLine -notmatch '--type=' } | ForEach-Object { if ($_.CommandLine -match '--mute-audio') { 'muted' } else { 'loud' } }`,
).split(/\s+/).filter(Boolean);
note("0 window is muted", webviews.length > 0 && webviews.every((w) => w === "muted"), `WebView2 processes on port ${port}: ${JSON.stringify(webviews)}`);

const planAsks = [];
p.on("request", (r) => {
  if (r.url().includes("/redo-range/plan")) planAsks.push(new URL(r.url()).search);
});
if (mock) {
  const wire = { started: 0, undone: false };
  const sse = (events) => events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");
  await p.route("**/redo-range/plan?*", (route) => {
    const q = new URL(route.request().url()).searchParams;
    const undo = wire.started > 0 && !wire.undone ? { start_ms: HOLE.startMs, end_ms: HOLE.endMs, made_at_ms: Date.now() } : null;
    return route.fulfill({
      json: { start_ms: Number(q.get("start_ms")), end_ms: Number(q.get("end_ms")), cues_replaced: 0, edits_replaced: 0, languages: ["zh-TW"], summary_exists: true, can_undo: undo !== null, undo },
    });
  });
  await p.route("**/redo-range/undo", (route) => {
    const restored = wire.started > 0 && !wire.undone;
    wire.undone = true;
    return route.fulfill({ json: restored ? { restored, start_ms: HOLE.startMs, end_ms: HOLE.endMs } : { restored, start_ms: null, end_ms: null } });
  });
  await p.route("**/redo-range", (route) => {
    wire.started += 1;
    wire.undone = false;
    return route.fulfill({ status: 202, json: { id: `redo-mock-${wire.started}`, kind: "redo_range", status: "queued" } });
  });
  await p.route("**/api/jobs/redo-mock-*/events*", (route) => {
    const first = route.request().url().includes("redo-mock-1/");
    const message = "No speech was found in this part, so its subtitles were left as they were.";
    const body = first
      ? sse([
          ["progress", { step: "asr", fraction: 0.5, overall: 0.4 }],
          ["done", { start_ms: HOLE.startMs, end_ms: HOLE.endMs, cues_before: 0, cues_after: 3, summary_stale: true, failed_cues: { "zh-TW": [3] } }],
        ])
      : sse([["failed", { error: message, error_notices: [{ code: "redo.noSpeech", params: {}, message }] }]]);
    return route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body });
  });
}

const shot = (name) => app.shot(name);
const tid = (id) => `[data-testid="${id}"]`;
const state = () =>
  p.evaluate(() => {
    const n = (id) => document.querySelector(`[data-testid="${id}"]`);
    return {
      open: n("redo-range") !== null,
      phase: n("redo-range")?.dataset.phase,
      in: n("rr-in")?.value,
      out: n("rr-out")?.value,
      holes: [...document.querySelectorAll('[data-testid="rr-hole"]')].map((b) => ({ text: b.textContent, pressed: b.getAttribute("aria-pressed") })),
      plan: n("rr-plan")?.dataset.state,
      planText: n("rr-plan")?.innerText,
      startDisabled: n("rr-start")?.disabled,
      outcome: n("rr-outcome")?.textContent ?? null,
      failed: n("rr-failed")?.textContent ?? null,
      failedFollowsOutcome: n("rr-failed")?.previousElementSibling === n("rr-outcome"),
      describedBy: n("rr-start")?.getAttribute("aria-describedby") === n("rr-plan")?.id && n("rr-plan")?.id !== "",
      stale: n("rr-stale") !== null,
      undo: n("rr-undo")?.textContent ?? null,
      focus: document.activeElement?.dataset?.testid ?? document.activeElement?.tagName,
    };
  });
const planSettled = () => p.waitForFunction(() => ["ready", "refused", "error"].includes(document.querySelector('[data-testid="rr-plan"]')?.dataset.state), null, { timeout: 15000 });

async function openPlayer(id = talk, at = 100) {
  await p.click(tid("home")).catch(() => undefined);
  await p.waitForSelector(tid("library-list"));
  await p.click(tid(`lib-play-${id}`));
  await p.waitForSelector(`${tid("cue-list")} li`, { timeout: 30000 });
  await p.waitForFunction(() => document.querySelector('[data-testid="video"]')?.readyState >= 1);
  await p.evaluate((to) => {
    const v = document.querySelector('[data-testid="video"]');
    v.muted = true;
    v.pause();
    v.currentTime = to;
  }, at);
  await sleep(400);
}
async function openDialog(how) {
  await p.click(tid(how === "row" ? "cue-hole-redo" : "redo-range-open"));
  await p.waitForSelector(tid("redo-range"));
  await p.evaluate(() => {
    const v = document.querySelector('[data-testid="rr-video"]');
    if (v) v.muted = true;
  });
  await planSettled();
}

const session = await p.context().newCDPSession(p);
const { windowId } = await session.send("Browser.getWindowForTarget");
const resize = async (width, height) => {
  await session.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "normal", width, height } });
  await sleep(700);
};
let r;
const reach = async () => {
  const before = await p.evaluate(() => {
    const r = document.querySelector('[data-testid="rr-start"]').getBoundingClientRect();
    return r.top >= 0 && r.bottom <= innerHeight;
  });
  const box = await p.locator('[data-testid="redo-range"] .modal-card').boundingBox();
  await p.mouse.move(box.x + box.width / 2, box.y + 40);
  for (let i = 0; i < 20; i++) await p.mouse.wheel(0, 400);
  await sleep(300);
  return p.evaluate((visibleBefore) => {
    const card = document.querySelector('[data-testid="redo-range"] .modal-card');
    const btn = document.querySelector('[data-testid="rr-start"]');
    const r = btn.getBoundingClientRect();
    const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return {
      viewport: `${innerWidth}x${innerHeight}`,
      visibleBefore,
      inView: r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth,
      hit: btn.contains(at),
      cardScrolls: card.scrollHeight > card.clientHeight + 1,
      cardSideways: card.scrollWidth > card.clientWidth + 1,
      cardInside: card.getBoundingClientRect().bottom <= innerHeight + 1 && card.getBoundingClientRect().top >= -1,
      enabled: !btn.disabled,
    };
  }, before);
};

const panel = () =>
  p.evaluate(() => {
    const n = (id) => document.querySelector(`[data-testid="${id}"]`);
    const inside = (el) => {
      const box = n("side-panel").getBoundingClientRect();
      const r = el?.getBoundingClientRect();
      return !!r && r.width > 0 && r.left >= box.left - 1 && r.right <= box.right + 1;
    };
    const rows = [...document.querySelectorAll('[data-testid="cue-list"] > li')].map((li) => li.dataset.testid);
    const hole = n("cue-hole");
    const foot = n("redo-range-open");
    return {
      rows: rows.filter((id) => id === "cue-hole").length,
      after: rows[rows.indexOf("cue-hole") - 1],
      before: rows[rows.indexOf("cue-hole") + 1],
      text: hole?.querySelector("span")?.textContent ?? null,
      button: n("cue-hole-redo")?.textContent ?? null,
      holeInside: inside(hole) && inside(n("cue-hole-redo")),
      foot: foot?.textContent ?? null,
      footInside: inside(foot) && foot.getBoundingClientRect().bottom <= innerHeight,
      hint: n("side-status")?.textContent ?? null,
    };
  });

// 0 the subtitle list says where the hole is, with a button for it, and the export menu no longer has the item
await openPlayer();
let list = await panel();
await shot("redo-00-list.png");
note("0 one hole row, between lines 10 and 11", list.rows === 1 && list.after === "cue-10" && list.before === "cue-11", JSON.stringify(list));
note("0 hole row in words", list.text === "0:59 到 2:31 沒有字幕，共 1 分 32 秒" && list.button === "重新辨識這一段" && list.holeInside, `"${list.text}" / "${list.button}", inside the panel ${list.holeInside}`);
note("0 button under the list beside the hint", list.foot === "字幕漏掉或有錯？重新辨識一段" && list.footInside && list.hint === "按兩下字幕可以編輯", `"${list.foot}" beside "${list.hint}", inside ${list.footInside}`);
await p.click(tid("export-menu"));
const menu = await p.evaluate(() => ({ redo: document.querySelector('[data-testid="export-redo-range"]') !== null, range: document.querySelector('[data-testid="export-burn-range"]') !== null }));
await shot("redo-00b-export-menu.png");
note("0 export menu has no redo item", !menu.redo && menu.range, JSON.stringify(menu));
await p.keyboard.press("Escape");
await sleep(200);
await resize(960, 600);
list = await panel();
await shot("redo-00c-list-960x600.png");
note("0 hole row and button readable at 960x600", list.rows === 1 && list.holeInside && list.footInside, JSON.stringify(list));
await resize(1280, 720);
await shot("redo-00d-list-1280x720.png");

// 1 the row of the hole opens the dialog on exactly that hole, listed as a quick pick
await p.evaluate(() => (document.querySelector('[data-testid="video"]').currentTime = 10));
await openDialog("row");
let s = await state();
await shot("redo-01-opened.png");
note("1 opens on the hole", s.in === "0:58.500" && s.out === "2:30.500", `player at 10 s, range ${s.in} to ${s.out}`);
note("1 one hole listed", s.holes.length === 1 && s.holes[0].text.includes("0:59 到 2:31") && s.holes[0].pressed === "true", JSON.stringify(s.holes));
note("1 start button is described by the plan text", s.describedBy === true, `aria-describedby points at rr-plan: ${s.describedBy}`);
note("1 plan asked once and said in words", planAsks.length === 1 && s.plan === "ready" && /保持不變/.test(s.planText ?? ""), `${planAsks.length} plan requests ${JSON.stringify(planAsks)}; plan "${s.planText}"`);

// 2 the first Escape in a time field only leaves the field, the second closes the dialog and gives the focus back to the row
await p.click(tid("rr-in"));
await p.keyboard.type("9");
await p.keyboard.press("Escape");
await sleep(150);
s = await state();
note("2 first Escape leaves the field", s.open && s.focus === "redo-range" && s.in === "0:58.500", `dialog open: ${s.open}, focus ${s.focus}, start field ${s.in}`);
await p.keyboard.press("Escape");
await p.waitForSelector(tid("redo-range"), { state: "detached" });
const focusAfter = await p.evaluate(() => document.activeElement?.dataset?.testid ?? document.activeElement?.tagName);
note("2 second Escape closes it", focusAfter === "cue-hole-redo", `focus after close ${focusAfter}`);

// 3 the button under the list opens it too; two quick edge marks ask the backend once
await openDialog("foot");
s = await state();
note("3 opens on 30 s from the player, outside the hole", s.in === "0:10.000" && s.out === "0:40.000", `player at 10 s, range ${s.in} to ${s.out}`);
const asked = planAsks.length;
await p.keyboard.press("ArrowRight");
await p.keyboard.press("i");
await p.keyboard.press("ArrowRight");
await p.keyboard.press("o");
await planSettled();
await sleep(500);
s = await state();
note("3 debounced plan", planAsks.length - asked === 1, `${planAsks.length - asked} plan request after two marks, range ${s.in} to ${s.out}, hole pressed ${s.holes[0]?.pressed}`);
await p.click(tid("rr-hole"));
await planSettled();
s = await state();
note("3 one click picks the hole", s.in === "0:58.500" && s.out === "2:30.500" && s.holes[0].pressed === "true", `range ${s.in} to ${s.out}`);

// 4 run it: progress, result, the summary offer and undo
const before = subsBefore();
await p.evaluate(() => {
  window.__rrSeen = [];
  new MutationObserver(() => {
    const bar = document.querySelector('[data-testid="rr-progress"]');
    if (bar) window.__rrSeen.push(bar.dataset.percent);
  }).observe(document.body, { subtree: true, childList: true, attributes: true });
});
await p.click(tid("rr-start"));
await p.waitForFunction(() => ["done", "failed", "stopped"].includes(document.querySelector('[data-testid="redo-range"]')?.dataset.phase), null, { timeout: mock ? 15000 : 600000 });
await planSettled();
await sleep(400);
s = await state();
const seen = await p.evaluate(() => window.__rrSeen);
await shot("redo-02-result.png");
note("4 progress bar shown while it runs", seen.length > 0, `percents seen on the bar (the mock sends progress and done in one chunk, so its 40% may not paint) ${JSON.stringify([...new Set(seen)])}`);
if (mock || s.phase === "done") {
  note("4 result said", s.phase === "done" && /原本有 \d+ 行字幕，現在有 \d+ 行/.test(s.outcome ?? ""), `phase ${s.phase}, outcome "${s.outcome}"`);
  note("4 summary offer and undo", s.stale && s.undo !== null, `summary stale note: ${s.stale}, undo "${s.undo}"`);
  if (mock) {
    note("4 failed translation warned after the done line", /^有 1 行新字幕無法翻譯成.+。播放器會照常標示翻譯失敗/.test(s.failed ?? "") && s.failedFollowsOutcome, `warning "${s.failed}", right after the done line: ${s.failedFollowsOutcome}`);
  }
} else {
  const same = subsBefore() === before;
  note("4 no speech leaves the subtitles", s.phase === "failed" && same, `phase ${s.phase}, outcome "${s.outcome}", subs file unchanged: ${same}`);
}

// 4b the longest footer, the result with its warning, the summary offer and undo, still reaches the start button in a 960 by 600 window
await resize(960, 600);
r = await reach();
await shot("redo-02b-result-960x600.png");
note("4b result footer at 960x600 start reachable", r.inView && r.hit && r.cardInside && !r.cardSideways, `${JSON.stringify(r)}`);
await resize(1280, 800);

// 5 undo puts the part back
if (s.undo !== null) {
  await p.click(tid("rr-undo"));
  await p.waitForFunction(() => document.querySelector('[data-testid="redo-range"]')?.dataset.phase === "undone", null, { timeout: 30000 });
  s = await state();
  await shot("redo-03-undone.png");
  note("5 undo", /0:59 到 2:31 的字幕已恢復原狀/.test(s.outcome ?? "") && (mock || subsBefore() === before), `outcome "${s.outcome}"`);
}

// 6 a part with no speech changes nothing and says so (in the mock the second job fails with redo.noSpeech)
if (mock) {
  await p.click(tid("rr-hole"));
  await planSettled();
  await p.click(tid("rr-start"));
  await p.waitForFunction(() => document.querySelector('[data-testid="redo-range"]')?.dataset.phase === "failed", null, { timeout: 15000 });
  s = await state();
  await shot("redo-04-no-speech.png");
  note("6 no speech said", /語音|No speech/.test(s.outcome ?? "") && subsBefore() === before, `outcome "${s.outcome}"`);
}

// 7 a small window: the picking state and the portrait video
await p.click(tid("rr-hole"));
await planSettled();
await resize(960, 600);
r = await reach();
await shot("redo-05-960x600.png");
note("7 960x600 start reachable", r.inView && r.hit && r.enabled && r.cardInside && !r.cardSideways, `${JSON.stringify(r)}`);
await resize(1280, 800);
r = await reach();
note("7 1280x800 start reachable", r.inView && r.hit && r.enabled && !r.cardSideways, `${JSON.stringify(r)}`);
await p.keyboard.press("Escape");
await p.waitForSelector(tid("redo-range"), { state: "detached" });

// 8 a portrait video (9:16): the preview keeps its box and the start button is as reachable
await openPlayer(portrait, 10);
await openDialog("foot");
s = await state();
note("8 portrait video has no hole to list", s.holes.length === 0 && (await p.locator(tid("rr-no-holes")).count()) === 1, `holes ${s.holes.length}, range ${s.in} to ${s.out}`);
await resize(960, 600);
r = await reach();
await shot("redo-06-portrait-960x600.png");
const picture = await p.evaluate(() => {
  const v = document.querySelector('[data-testid="rr-video"]');
  return { w: v.videoWidth, h: v.videoHeight };
});
note("8 portrait 960x600 start reachable", picture.h > picture.w && r.inView && r.hit && r.cardInside && !r.cardSideways, `video ${picture.w}x${picture.h}; ${JSON.stringify(r)}`);
await resize(1280, 800);
await p.keyboard.press("Escape");
await p.waitForSelector(tid("redo-range"), { state: "detached" });

const info = await app.closeWindow();
note("9 shutdown", info.leftovers.length === 0 && strayProcesses(strays0).length === 0, `leftovers ${JSON.stringify(info.leftovers)}`);
console.log(`backend: ${mock ? "mocked in the page (REDO_MOCK=1)" : "the build's own"}`);
const failed = results.filter((r) => !r.ok);
console.log(`${results.length - failed.length}/${results.length} passed`);
process.exit(failed.length ? 1 : 0);
