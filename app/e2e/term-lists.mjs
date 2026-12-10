// Term lists in the real window, with the real model: make two lists, turn both on and pick the
// wording where they differ (the picker must stay inside a 960 px window), translate a video and see
// the fixes the translation made by itself, plant wrong terms by hand, correct them with the lists,
// undo one fix, check the review and the edits after a restart, then list a look-alike as a term of
// its own and see it kept.
// node app/e2e/term-lists.mjs <projects-dir> <video> <shots-dir>
// Uses the VST_USER_DATA, VST_CDP_PORT and VST_APP_EXE of the environment.
import { launch, sleep } from "./lib.mjs";

const [projects, video, shots] = process.argv.slice(2);
if (!projects || !video || !shots) throw new Error("usage: term-lists.mjs <projects> <video> <shots>");

const T = (id) => `[data-testid="${id}"]`;
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? `: ${detail}` : ""}`);
};

/** Every cue row of the list: its id and its translation. */
const cues = (p) =>
  p.$$eval('[data-testid="cue-list"] li[data-testid^="cue-"]', (rows) =>
    rows.map((row) => ({ id: row.dataset.testid.slice(4), zh: row.querySelector(".zh")?.textContent ?? "" })),
  );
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
app = await launch({ projects, shots, port: Number(process.env.VST_CDP_PORT ?? 9335), readyMs: 120000 });
let p = app.page;
await p.click(T("settings-open"));
await p.click(T("section-terms"));
await p.waitForSelector(T("terms-section"));
await makeList(p, "Fan names", [
  ["King Dedede", "德德德大王"],
  ["Meta Knight", "魅塔騎士"],
  // spelled as the person writes it, not as recognition does, so the model writes Kirby and the run after the
  // translation must replace it
  ["Kirbi", "Kirbi"],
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

// ---------- 3b. the fixes the translation made by itself ----------
await p.waitForSelector(T("term-fix-auto"), { timeout: 30000 });
const autoRows = await p.$$eval('[data-testid^="term-fix-row-"]', (items) => items.map((i) => i.innerText.replace(/\s+/g, " ")));
for (const r of autoRows) console.log(`  auto fix ${r}`);
check("the translation replaced the look-alike of a listed term by itself", autoRows.length > 0 && !allText.includes("Kirby") && allText.includes("Kirbi"), `${autoRows.length} fixes`);
check("a name the translation kept as recognition misheard it is replaced", allText.includes("瓦豆魯迪") && !/\bWa\w* D\b/.test(allText), `瓦豆魯迪 ${allText.split("瓦豆魯迪").length - 1}x`);
await app.shot("03b-auto-review.png");
await p.click(T("term-fix-done"));
await p.waitForSelector(T("term-fix-panel"), { state: "detached" });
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
const named = (await cues(p)).filter((c) => !/帝帝帝大王|瓦豆魯迪|魅塔騎士|Kirbi/.test(c.zh));
/* one right and one wrong mention, the wrong one only, and an ordinary word that looks a little like the term */
const target = (await cues(p)).find((c) => c.zh.split("帝帝帝大王").length === 2);
const both = `帝帝帝大王來了，德德大王也笑了。`;
const only = named.at(-1);
const plain = named.at(-2);
await plant(target.id, both);
await plant(only.id, "德德大王生氣了。");
await plant(plain.id, "魔王出現了。");
const planted = both;
await app.shot("04-planted.png");

// ---------- 5. correct ----------
await p.click(T("terms-correct"));
await p.waitForSelector(T("term-fix-panel"), { timeout: 10 * 60 * 1000 });
await sleep(800);
const fixedText = await zhOf(p, target.id);
const rows = await p.$$eval('[data-testid^="term-fix-row-"]', (items) => items.map((i) => ({ id: i.dataset.testid.slice(13), state: i.dataset.state, text: i.innerText.replace(/\s+/g, " ") })));
const counts = await p.$eval(T("term-fix-counts"), (el) => el.innerText).catch(() => "");
for (const r of rows) console.log(`  fix ${r.id} [${r.state}] ${r.text}`);
check("one right and one wrong mention: the wrong one replaced", fixedText === "帝帝帝大王來了，帝帝帝大王也笑了。", `${fixedText}; ${rows.length} fixes; ${counts}`);
check("the wrong mention alone replaced", (await zhOf(p, only.id)) === "帝帝帝大王生氣了。", await zhOf(p, only.id));
check("an ordinary look-alike word left as it is", (await zhOf(p, plain.id)) === "魔王出現了。", await zhOf(p, plain.id));
const others = (await cues(p)).filter((c) => ![target.id, only.id, plain.id].includes(c.id));
console.log(`other lines: ${others.map((c) => `\n  ${c.id}: ${c.zh}`).join("")}`);
await app.shot("05-review.png");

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
app = await launch({ projects, shots, port: Number(process.env.VST_CDP_PORT ?? 9335), readyMs: 120000 });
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
