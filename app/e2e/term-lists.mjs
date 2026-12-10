// Term lists in the real window, with the real model: make two lists, turn both on and pick the
// wording where they differ (the picker must stay inside a 960 px window), translate a video and see
// what the translation fixed by itself, plant wrong terms by hand, correct them with the lists (a
// look-alike changes only where the talk says the term and the model agrees, else it is a suggestion),
// apply a suggestion, undo one fix, check the review and the edits after a restart, then list a
// look-alike as a term of its own and see it kept.
// node app/e2e/term-lists.mjs <projects-dir> <video> <shots-dir>
// A video that does not exist yet is made: the talk below read by the Windows voice (needs ffmpeg).
// Uses the VST_USER_DATA, VST_CDP_PORT and VST_APP_EXE of the environment.
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { launch, powershell, sleep } from "./lib.mjs";

const [projects, video, shots] = process.argv.slice(2);
if (!projects || !video || !shots) throw new Error("usage: term-lists.mjs <projects> <video> <shots>");

/** The talk of the clip. The lines the driver plants in are found by what their talk says. */
const TALK = [
  "Welcome back to our weekly game talk.",
  "Today we look at the new Kirby game.",
  "The first level is Dream Land.",
  "King Dedede arrives, and King Dedede laughs too.",
  "This time King Dedede is not the villain.",
  "He asks Kirby for help, and Waddle Dee follows them with food.",
  "Later, Meta Knight appears on the tower.",
  "Suddenly King Dedede gets angry.",
  "Waddle Dee baked a cake.",
  "The demon king appears at the castle.",
  "That is all for today.",
];

function makeClip(target) {
  const wav = `${target}.wav`;
  const said = TALK.map((line) => `$p.AppendText('${line.replace(/'/g, "''")}'); $p.AppendBreak([TimeSpan]::FromMilliseconds(1200));`).join(" ");
  powershell(
    `Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SelectVoice(($s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq 'en-US' } | Select-Object -First 1).VoiceInfo.Name); $p = New-Object System.Speech.Synthesis.PromptBuilder; ${said} $s.SetOutputToWaveFile('${wav}'); $s.Speak($p); $s.Dispose()`,
  );
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=navy:s=640x360:r=25", "-i", wav, "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", target]);
}
if (!existsSync(video)) makeClip(video);

const T = (id) => `[data-testid="${id}"]`;
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `: ${detail}` : ""}`);
};

/** Every cue row of the list: its id, its talk and its translation. */
const cues = (p) =>
  p.$$eval('[data-testid="cue-list"] li[data-testid^="cue-"]', (rows) =>
    rows.map((row) => ({ id: row.dataset.testid.slice(4), src: row.querySelector(".src")?.textContent ?? "", zh: row.querySelector(".zh")?.textContent ?? "" })),
  );
/** The first line whose talk matches `re` and is none of `not`. */
const lineSaying = async (p, re, not = []) => (await cues(p)).find((c) => re.test(c.src) && !not.includes(c.id));
const reviewRows = (p) =>
  p.$$eval('[data-testid^="term-fix-row-"]', (items) => items.map((i) => ({ id: i.dataset.testid.slice(13), state: i.dataset.state, suggested: i.dataset.suggested === "true", text: i.innerText.replace(/\s+/g, " ") })));
const zhOf = async (p, id) => (await cues(p)).find((c) => c.id === id)?.zh ?? null;

async function makeList(p, name, rows) {
  await p.click(T("terms-new"));
  await p.waitForSelector(T("terms-editor"));
  await p.fill(T("terms-name"), name);
  // a new list opens with one empty row
  for (const [at, [said, wanted]] of rows.entries()) {
    if (at > 0) await p.click(T("terms-add-row"));
    await p.fill(T(`terms-said-${at}`), said);
    await p.fill(T(`terms-wanted-${at}-zh-TW`), wanted);
  }
  await p.click(T("terms-save"));
  await p.waitForFunction((sel) => document.querySelector(sel)?.disabled === true, T("terms-save"));
}

async function openVideo(p) {
  await p.fill(T("video-path"), video);
  await p.click(T("import"));
}

/**
 * The window, ready. The user data folder needs only the Whisper and Qwen3 files, so the first-run wizard would ask
 * for the rest of the profile: leave it as a person can, then wait for ready.
 */
async function open() {
  const opened = await launch({ projects, shots, port: Number(process.env.VST_CDP_PORT ?? 9335), ready: "body" });
  await opened.page.evaluate(() => localStorage.setItem("vst.wizard.skipped", "1"));
  await opened.page.reload();
  await opened.page.waitForSelector(T("ready"), { timeout: 120000 });
  return opened;
}

// ---------- 1. two lists ----------
let app;
/** Closes the window when a step fails, so no app stays open. */
const bail = async (error) => {
  console.error(error);
  await app?.closeWindow().catch(() => app.kill());
  process.exit(1);
};
process.on("unhandledRejection", bail);
process.on("uncaughtException", bail);
app = await open();
let p = app.page;
await p.click(T("settings-open"));
await p.click(T("section-terms"));
await p.waitForSelector(T("terms-section"));
await makeList(p, "Fan names", [
  ["King Dedede", "德德德大王"],
  ["Meta Knight", "魅塔騎士"],
]);
await app.shot("01a-fan-list.png");
await p.click(T("terms-back"));
await makeList(p, "Kirby (official)", [
  ["King Dedede | King DeDeDe", "帝帝帝大王"],
  ["Waddle Dee", "瓦豆魯迪"],
]);
await app.shot("01b-official-list.png");
await p.click(T("terms-back"));
await p.waitForSelector('[data-testid^="terms-list-"]');
const lists = await p.$$eval('[data-testid^="terms-list-"]', (items) => items.map((i) => ({ id: i.dataset.testid.slice(11), text: i.textContent })));
check("two lists made", lists.length === 2, lists.map((l) => l.text).join(" / "));
await app.shot("01c-two-lists.png");
const official = lists.find((l) => l.text.includes("official")).id;

// ---------- 2. both on, the conflict picked ----------
await p.click(T("settings-open"));
await p.waitForSelector(T("ready"));
await p.selectOption(T("source-lang"), "en").catch(() => undefined);
await p.selectOption(T("target-lang"), "zh-TW").catch(() => undefined);
await p.click(T("term-pick"));
for (const list of lists) await p.check(T(`term-pick-list-${list.id}`));
await p.waitForSelector(T("term-conflicts"));
const before = await p.$eval(T("term-conflicts"), (el) => el.innerText);
await app.shot("02a-both-on-conflict.png");
const session = await p.context().newCDPSession(p);
const { windowId } = await session.send("Browser.getWindowForTarget");
for (const width of [960, 1280]) {
  await session.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "normal", width, height: 760 } });
  await sleep(700);
  const box = await p.$eval(T("term-pick-popover"), (el) => {
    const r = el.getBoundingClientRect();
    return { left: Math.round(r.left), right: Math.round(r.right), bottom: Math.round(r.bottom), vw: innerWidth, vh: innerHeight, scroll: document.documentElement.scrollWidth };
  });
  check(`the picker stays inside the window at ${width} px`, box.left >= 0 && box.right <= box.vw && box.bottom <= box.vh && box.scroll <= box.vw, JSON.stringify(box));
  await app.shot(`02c-picker-${width}.png`);
}
const radio = `[data-testid^="term-conflict-"][data-testid$="-${official}"][type="radio"]`;
await p.check(radio);
const picked = await p.$eval(radio, (el) => el.checked);
check("conflict shown and the official wording picked", before.includes("德德德大王") && before.includes("帝帝帝大王") && picked, before.replace(/\s+/g, " "));
await app.shot("02b-official-picked.png");
await p.keyboard.press("Escape");

// ---------- 3. translate ----------
const started = Date.now();
await openVideo(p);
await p.waitForSelector('[data-testid="cue-list"] li', { timeout: 20 * 60 * 1000 });
const translated = await cues(p);
const allText = translated.map((c) => c.zh).join("\n");
console.log(`translated in ${Math.round((Date.now() - started) / 1000)} s, ${translated.length} cues`);
for (const c of translated) console.log(`  ${c.id}: ${c.zh}`);
check("the listed wording is used", allText.includes("帝帝帝大王") && !allText.includes("德德德大王"), `帝帝帝大王 ${allText.split("帝帝帝大王").length - 1}x, 瓦豆魯迪 ${allText.split("瓦豆魯迪").length - 1}x`);
await app.shot("03-translated.png");

// ---------- 3b. what the translation fixed by itself ----------
/* a translation that got every listed term right makes no review */
const auto = await p.waitForSelector(T("term-fix-auto"), { timeout: 30000 }).catch(() => null);
const autoRows = auto ? await reviewRows(p) : [];
for (const r of autoRows) console.log(`  auto ${r.suggested ? "suggestion" : "fix"} [${r.state}] ${r.text}`);
const byId = new Map(translated.map((c) => [c.id, c]));
const NAMED = /king d|dedede|wad|waldo|wado|meta knight/i;
const autoChanged = autoRows.filter((r) => !r.suggested);
check(
  "the translation changed by itself only lines whose talk says a listed term",
  autoChanged.every((r) => NAMED.test(byId.get(r.id)?.src ?? "")),
  autoChanged.map((r) => `${r.id}: ${byId.get(r.id)?.src}`).join(" | ") || "no change",
);
check("a suggestion of the translation is not written into its line", autoRows.filter((r) => r.suggested).every((r) => r.state === "suggested"), `${autoRows.filter((r) => r.suggested).length} suggestions`);
check("no Latin rendering of Waddle Dee is left", !/\bWa\w* ?D(ee)?\b/.test(allText), `瓦豆魯迪 ${allText.split("瓦豆魯迪").length - 1}x`);
await app.shot("03b-auto-review.png");
if (auto) {
  await p.click(T("term-fix-done"));
  await p.waitForSelector(T("term-fix-panel"), { state: "detached" });
}
await sleep(1000);

// ---------- 4. plant wrong terms ----------
async function plant(id, text) {
  const box = `${T(`cue-${id}`)} ${T("edit-text")}`;
  /* a row that the list moves under the pointer between the two clicks opens no editor: try again */
  for (let tries = 0; tries < 3 && (await zhOf(p, id)) !== text; tries++) {
    if (!(await p.$(box))) await p.dblclick(`${T(`cue-${id}`)} button`);
    if (!(await p.waitForSelector(box, { timeout: 5000 }).catch(() => null))) continue;
    await p.fill(box, text);
    await p.press(box, "Enter", { timeout: 5000 }).catch((e) => console.log(`  plant ${id}: ${e.message.split("\n")[0]}`));
    await sleep(800);
  }
  check(`planted in line ${id}`, (await zhOf(p, id)) === text, text);
}
/* by what each line's talk says: twice the name (one right and one wrong mention), the name once (the wrong
   one only), no name at all (a look-alike there is only a suggestion), and a demon king (an ordinary word) */
const target = await lineSaying(p, /arrives[^]*laughs/i); // recognition may write the name Didit
const only = await lineSaying(p, /angry/i);
const quiet = await lineSaying(p, /dream ?land/i);
const plain = await lineSaying(p, /demon/i);
const four = [target, only, quiet, plain];
check(
  "the lines to plant in are found by their talk",
  four.every(Boolean) && new Set(four.map((c) => c.id)).size === 4 && !/dedede|king de/i.test(quiet.src) && !/dedede|king de/i.test(plain.src),
  four.map((c) => c?.src).join(" | "),
);
if (!four.every(Boolean)) await bail(new Error("recognition did not give the lines the lane plants in"));
const both = `帝帝帝大王來了，德德大王也笑了。`;
await plant(target.id, both);
await plant(only.id, "德德大王生氣了。");
await plant(quiet.id, "德德大王來了。");
await plant(plain.id, "魔王出現了。");
const planted = both;
await app.shot("04-planted.png");

// ---------- 5. correct ----------
await p.click(T("terms-correct"));
await p.waitForSelector(T("term-fix-panel"), { timeout: 10 * 60 * 1000 });
await sleep(800);
const fixedText = await zhOf(p, target.id);
const rows = await reviewRows(p);
const counts = await p.$eval(T("term-fix-counts"), (el) => el.innerText).catch(() => "");
for (const r of rows) console.log(`  ${r.suggested ? "suggestion" : "fix"} ${r.id} [${r.state}] ${r.text}`);
check("one right and one wrong mention: the wrong one replaced", fixedText === "帝帝帝大王來了，帝帝帝大王也笑了。", `${fixedText}; ${rows.length} rows; ${counts}`);
check("the wrong mention alone replaced", (await zhOf(p, only.id)) === "帝帝帝大王生氣了。", await zhOf(p, only.id));
check("an ordinary look-alike word left as it is", (await zhOf(p, plain.id)) === "魔王出現了。" && !rows.some((r) => r.id === plain.id), await zhOf(p, plain.id));
const offered = rows.find((r) => r.id === quiet.id);
check("a look-alike whose talk says no name is only suggested", (await zhOf(p, quiet.id)) === "德德大王來了。" && offered?.suggested && offered.state === "suggested", `${await zhOf(p, quiet.id)}; ${offered?.text}`);
const others = (await cues(p)).filter((c) => ![target.id, only.id, quiet.id, plain.id].includes(c.id));
console.log(`other lines: ${others.map((c) => `\n  ${c.id}: ${c.zh}`).join("")}`);
await app.shot("05-review.png");

// ---------- 5b. apply the suggestion ----------
await p.click(T(`term-fix-apply-${quiet.id}`));
await p.waitForFunction((sel) => document.querySelector(sel)?.dataset.state === "applied", T(`term-fix-row-${quiet.id}`));
await sleep(500);
check("one click applies a suggestion", (await zhOf(p, quiet.id)) === "帝帝帝大王來了。", await zhOf(p, quiet.id));
await app.shot("05b-suggestion-applied.png");

// ---------- 6. undo ----------
const fix = rows.find((r) => r.id === target.id);
await p.click(T(`term-fix-undo-${fix.id}`));
await p.waitForFunction((sel) => document.querySelector(sel)?.dataset.state === "undone", T(`term-fix-row-${fix.id}`));
await sleep(500);
check("undo puts the hand edit back", (await zhOf(p, target.id)) === planted, await zhOf(p, target.id));
await app.shot("06-undone.png");

// ---------- 7. restart ----------
const closed = await app.closeWindow();
check("nothing left after closing", closed.leftovers.length === 0, closed.leftovers.join(", ") || "none");
app = await open();
p = app.page;
await openVideo(p);
await p.waitForSelector('[data-testid="cue-list"] li', { timeout: 60000 });
await p.waitForSelector(T("term-fix-panel"), { timeout: 30000 });
const state = await p.$eval(T(`term-fix-row-${fix.id}`), (el) => el.dataset.state);
check("after a restart the review and the undone fix are still there", state === "undone" && (await zhOf(p, target.id)) === planted, `${state}; ${await zhOf(p, target.id)}`);
await app.shot("07-after-restart.png");
await p.click(T(`term-fix-redo-${fix.id}`));
await p.waitForFunction((sel) => document.querySelector(sel)?.dataset.state === "applied", T(`term-fix-row-${fix.id}`));
await sleep(500);
check("redo applies the fix again", (await zhOf(p, target.id)).includes("帝帝帝大王"), await zhOf(p, target.id));
await app.shot("08-redone.png");

// ---------- 8. a look-alike the person lists keeps its wording ----------
await p.click(T("settings-open"));
await p.click(T("section-terms"));
await p.click(T(`terms-list-${official}`));
await p.waitForSelector(T("terms-editor"));
await p.click(T("terms-add-row"));
await p.fill(T("terms-said-2"), "Dede Daiou");
await p.fill(T("terms-wanted-2-zh-TW"), "德德大王");
await p.click(T("terms-save"));
await p.waitForFunction((sel) => document.querySelector(sel)?.disabled === true, T("terms-save"));
await app.shot("09a-listed-look-alike.png");
await p.click(T("terms-back"));
await openVideo(p);
await p.waitForSelector('[data-testid="cue-list"] li', { timeout: 60000 });
await plant(only.id, "德德大王又來了。");
await p.click(T("terms-correct"));
await p.waitForSelector(T("term-fix-run"), { timeout: 30000 });
await p.waitForSelector(T("term-fix-run"), { state: "detached", timeout: 10 * 60 * 1000 });
await sleep(1500);
check("a look-alike listed as a term of its own is kept", (await zhOf(p, only.id)) === "德德大王又來了。", await zhOf(p, only.id));
await app.shot("09b-look-alike-kept.png");
const end = await app.closeWindow();
check("nothing left after the last close", end.leftovers.length === 0, end.leftovers.join(", ") || "none");
process.exit(results.every(Boolean) ? 0 : 1);
