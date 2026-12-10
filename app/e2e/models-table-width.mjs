// The settings model table at window widths 960 to 1440 px, in each window language. A table must never scroll sideways
// under the pinned Actions column, and a block layout must never overflow its page.
// Usage: VST_USER_DATA=<disposable folder> WEBVIEW2_USER_DATA_FOLDER=<folder> [VST_APP_EXE=<exe>] [VST_CDP_PORT=<port>] \
//        node models-table-width.mjs <shots-dir> [<projects-dir>]
// It switches the window language in the user data folder, so give it a disposable copy. Exit 1 on a failed check.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, sleep } from "./lib.mjs";

const [shots, projectsArg] = process.argv.slice(2);
if (!shots) throw new Error("usage: models-table-width.mjs <shots-dir> [<projects-dir>]");
const projects = projectsArg ?? join(shots, "projects");
mkdirSync(projects, { recursive: true });
const WIDTHS = (process.env.TABLE_WIDTHS ?? "960,1100,1180,1280,1359,1360,1440").split(",").map(Number);
const LOCALES = (process.env.TABLE_LOCALES ?? "zh-TW,en,zh-CN,ja").split(",");
const T = (id) => `[data-testid="${id}"]`;
const failures = [];
const check = (ok, what, detail = "") => {
  console.log(`${ok ? "PASS" : "FAIL"} ${what}${detail ? ` | ${detail}` : ""}`);
  if (!ok) failures.push(what);
};

const app = await launch({ projects, shots });
const p = app.page;
const session = await p.context().newCDPSession(p);
const { windowId } = await session.send("Browser.getWindowForTarget");
const resize = async (width, height) => {
  await session.send("Browser.setWindowBounds", { windowId, bounds: { windowState: "normal", width, height } });
  await sleep(600);
};

const measure = () =>
  p.evaluate(() => {
    const wrap = document.querySelector(".table-wrap");
    const body = document.querySelector(".settings-body");
    const table = document.querySelector('[data-testid="inv-table"]');
    const head = getComputedStyle(table.querySelector("thead")).display;
    return {
      innerWidth,
      asBlocks: head === "none",
      pageOverflow: Math.max(document.documentElement.scrollWidth - innerWidth, body.scrollWidth - body.clientWidth),
      scrolls: wrap.scrollWidth - wrap.clientWidth,
    };
  });

try {
  await p.click(T("settings-open"));
  await p.waitForSelector(T("settings-page"));
  for (const locale of LOCALES) {
    await p.click(T("section-language"));
    await p.selectOption(T("ui-language"), locale);
    await p.waitForSelector(T("language-saved"));
    await p.click(T("section-models"));
    await p.waitForSelector(T("inv-table"), { timeout: 30000 });
    await sleep(1000);
    for (const width of WIDTHS) {
      await resize(width, 760);
      const m = await measure();
      check(m.scrolls <= 0, `${locale} at ${width} px: the model table does not scroll sideways`, `${m.asBlocks ? "blocks" : "table"}, ${m.scrolls} px beyond its box`);
      check(m.pageOverflow <= 0, `${locale} at ${width} px: the page does not overflow`, `${m.pageOverflow} px`);
      if (locale === "zh-TW" || locale === "ja") await app.shot(`models-${locale}-${width}.png`);
    }
  }
} finally {
  const { leftovers } = await app.closeWindow();
  check(leftovers.length === 0, "window closed, nothing of the app left", leftovers.join(", "));
}
process.exit(failures.length ? 1 : 0);
