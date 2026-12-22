// The settings section 支援語言 / Supported languages in the real window: reached by keyboard from the settings nav, one card per
// video language read from GET /api/languages, and whether the mixed Japanese and English talk can run on this computer.
// It is shown in every window language at 1280 and 960 px, with no sideways overflow.
// Usage: VST_USER_DATA=<disposable folder> WEBVIEW2_USER_DATA_FOLDER=<folder> [VST_APP_EXE=<exe>] \
//        node supported-languages.mjs <shots-dir> <mixed-ready: true|false> [port]
// A user data folder with the Qwen3 engine files (and a GPU profile) gives `true`, an empty one `false`. It switches the
// window language in that folder, so give it a disposable one. Exit 1 on a failed check.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, sleep } from "./lib.mjs";

const [shots, mixedReadyArg, port = "9361"] = process.argv.slice(2);
if (!shots || !["true", "false"].includes(mixedReadyArg)) throw new Error("usage: supported-languages.mjs <shots-dir> <true|false> [port]");
if (!process.env.VST_USER_DATA || !process.env.WEBVIEW2_USER_DATA_FOLDER) throw new Error("set VST_USER_DATA and WEBVIEW2_USER_DATA_FOLDER to disposable folders");
const mixedReady = mixedReadyArg === "true";
const projects = join(shots, "projects");
mkdirSync(projects, { recursive: true });
const LOCALES = ["zh-TW", "en", "zh-CN", "ja"];
const WIDTHS = [1280, 960];
const SOURCES = ["en", "ja", "ja+en", "zh"];
const T = (id) => `[data-testid="${id}"]`;
const failures = [];
const check = (ok, what, detail = "") => {
  console.log(`${ok ? "PASS" : "FAIL"} ${what}${detail ? ` | ${detail}` : ""}`);
  if (!ok) failures.push(what);
};

const app = await launch({ projects, shots, port: Number(port), ready: "body" });
const p = app.page;
await p.evaluate(() => localStorage.setItem("vst.wizard.skipped", "1"));
await p.reload();
await p.waitForSelector(T("ready"), { timeout: 30000 });
const session = await p.context().newCDPSession(p);
const { windowId } = await session.send("Browser.getWindowForTarget");
const resize = async (width, height) => {
  await session.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "normal", width, height } });
  await sleep(600);
};

const measure = () =>
  p.evaluate((codes) => {
    const body = document.querySelector(".settings-body");
    const section = document.querySelector('[data-testid="langs-section"]');
    const beyond = (el, box) => Math.round(el.getBoundingClientRect().right - box.getBoundingClientRect().right);
    const cards = codes.map((code) => document.querySelector(`[data-testid="langs-source-${code}"]`));
    const children = [...section.querySelectorAll("*")];
    return {
      innerWidth,
      pageOverflow: Math.max(document.documentElement.scrollWidth - innerWidth, body.scrollWidth - body.clientWidth),
      cardOverflow: Math.max(...cards.map((card) => card.scrollWidth - card.clientWidth)),
      pastSection: Math.max(...children.map((el) => beyond(el, section))),
      cardWidth: Math.round(cards[0].getBoundingClientRect().width),
      ready: Object.fromEntries(cards.map((card, i) => [codes[i], card.getAttribute("data-ready")])),
      reason: document.querySelector('[data-testid="langs-reason-ja+en"]')?.textContent ?? null,
      needs: [...document.querySelectorAll('[data-testid="langs-needs-ja+en"] li')].map((li) => li.textContent),
      experimentalJa: document.querySelectorAll('[data-testid="langs-experimental-ja"] li').length,
      supportedJa: document.querySelectorAll('[data-testid="langs-supported-ja"] li').length,
      experimentalZh: document.querySelectorAll('[data-testid="langs-experimental-zh"] li').length,
      supportedZh: document.querySelectorAll('[data-testid="langs-supported-zh"] li').length,
      experimentalMixed: document.querySelectorAll('[data-testid="langs-experimental-ja+en"] li').length,
      supportedMixed: document.querySelectorAll('[data-testid="langs-supported-ja+en"] li').length,
      dimmed: getComputedStyle(cards[2].querySelector(".langs-list")).opacity,
    };
  }, SOURCES);

const shoot = async (name) => {
  await p.$eval(".settings-body", (el) => el.scrollTo(0, 0));
  await p.screenshot({ path: join(shots, `${name}-top.png`) });
  await p.$eval(".settings-body", (el) => el.scrollTo(0, el.scrollHeight));
  await sleep(200);
  await p.screenshot({ path: join(shots, `${name}-bottom.png`) });
  await p.$eval(".settings-body", (el) => el.scrollTo(0, 0));
};

try {
  await resize(1280, 800);
  await p.click(T("settings-open"));
  await p.waitForSelector(T("settings-page"));

  await p.focus(T("section-models"));
  let tabs = 0;
  while (tabs < 12 && (await p.evaluate(() => document.activeElement?.getAttribute("data-testid"))) !== "section-languages") {
    await p.keyboard.press("Tab");
    tabs++;
  }
  const focused = await p.evaluate(() => document.activeElement?.getAttribute("data-testid"));
  check(focused === "section-languages", "Tab from the first settings entry reaches the supported languages entry", `${tabs} presses of Tab`);
  await p.screenshot({ path: join(shots, "keyboard-focus.png") });
  await p.keyboard.press("Enter");
  await p.waitForSelector(T("langs-source-zh"), { timeout: 15000 });
  check((await p.getAttribute(T("section-languages"), "aria-current")) === "page", "Enter opens the section");

  for (const locale of LOCALES) {
    await p.click(T("section-language"));
    await p.selectOption(T("ui-language"), locale);
    await p.waitForSelector(T("language-saved"));
    await p.click(T("section-languages"));
    await p.waitForSelector(T("langs-source-zh"), { timeout: 15000 });
    await sleep(400);
    for (const width of WIDTHS) {
      await resize(width, 800);
      const m = await measure();
      const where = `${locale} at ${width} px`;
      check(m.pageOverflow <= 0, `${where}: the page does not scroll sideways`, `${m.pageOverflow} px, window ${m.innerWidth} px`);
      check(m.cardOverflow <= 0 && m.pastSection <= 0, `${where}: nothing sticks out of a card or the section`, `card ${m.cardOverflow} px, section ${m.pastSection} px, card width ${m.cardWidth} px`);
      check(m.ready["ja+en"] === String(mixedReady), `${where}: the mixed talk is ${mixedReady ? "ready" : "not available"} here`, JSON.stringify(m.ready));
      check(["en", "ja", "zh"].every((code) => m.ready[code] === "true"), `${where}: English, Japanese and Chinese are ready`);
      check(mixedReady ? m.reason === null : Boolean(m.reason), `${where}: the reason is ${mixedReady ? "absent" : "shown"}`, m.reason ?? "none");
      if (!mixedReady) check(Number(m.dimmed) < 1, `${where}: the lists of the mixed talk are dimmed`, `opacity ${m.dimmed}`);
      check(m.needs.length === 2 && m.needs.some((need) => need.includes("Qwen3-ASR")), `${where}: the mixed talk names two needs, a GPU and the Qwen3-ASR files`, m.needs.join(" / "));
      check(m.supportedJa === 3 && m.experimentalJa === 10, `${where}: a Japanese talk lists 3 supported and 10 experimental languages`, `${m.supportedJa} and ${m.experimentalJa}`);
      check(m.supportedZh === 1 && m.experimentalZh === 11, `${where}: a Chinese talk lists 1 supported and 11 experimental languages`, `${m.supportedZh} and ${m.experimentalZh}`);
      check(m.supportedMixed === 1 && m.experimentalMixed === 12, `${where}: a mixed talk lists 1 supported and 12 experimental languages`, `${m.supportedMixed} and ${m.experimentalMixed}`);
      await shoot(`langs-${locale}-${width}`);
    }
  }
} finally {
  const { leftovers } = await app.closeWindow();
  check(leftovers.length === 0, "window closed, nothing of the app left", leftovers.join(", "));
}
process.exit(failures.length ? 1 : 0);
