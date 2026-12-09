import { describe, expect, it } from "vitest";
import { HTML_LANG } from "./locale";

const fs = (await import("node:fs" as string)) as { readFileSync: (path: URL, encoding: string) => string };

const css = fs.readFileSync(new URL("../styles.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
/** A selector list split at its top-level commas, so `:is(:lang(a), :lang(b))` stays one selector. */
function splitList(list: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let start = 0;
  [...list].forEach((c, i) => {
    if (c === "(") depth++;
    if (c === ")") depth--;
    if (c === "," && depth === 0) {
      out.push(list.slice(start, i));
      start = i + 1;
    }
  });
  return [...out, list.slice(start)].map((s) => s.trim());
}
/** main's `:lang(ja)` rule, for text below the root of a window that is not Japanese. */
const MAIN_JA_RULE = ":where(:root:not(:lang(ja)) *):lang(ja)";
const selectors = [...css.matchAll(/([^{}]+)\{/g)].flatMap((m) => splitList(m[1] ?? "")).filter((s) => s.includes(":lang("));

describe("the lang-aware font rules in styles.css", () => {
  it("scope every :lang() rule to the root of a window, apart from the one rule main has", () => {
    // An unscoped :lang(ja) matches every element of a Japanese window and replaces each one's own font stack.
    const loose = selectors.filter((s) => !s.startsWith(":root:lang(") && s !== MAIN_JA_RULE);
    expect(loose).toEqual([]);
  });

  it("give the root of each window language other than English its own CJK stack", () => {
    for (const tag of [HTML_LANG.ja, HTML_LANG["zh-CN"]]) expect(css).toMatch(new RegExp(`:root:lang\\(${tag}\\)\\s*\\{[^}]*--font-sans:`));
  });

  it("draw text that declares Japanese, Traditional or Simplified Chinese with that script's fonts in a Japanese or Simplified Chinese window", () => {
    expect(selectors).toContain(MAIN_JA_RULE);
    expect(selectors).toContain(":root:lang(ja) [lang]:not(:root):lang(ja)");
    for (const root of [":root:lang(ja)", ":root:lang(zh-Hans)"]) {
      expect(css).toContain(`${root} [lang]:not(:root):is(:lang(zh-TW), :lang(zh-HK), :lang(zh-MO), :lang(zh-Hant))`);
      expect(css).toContain(`${root} [lang]:not(:root):is(:lang(zh-CN), :lang(zh-SG), :lang(zh-Hans))`);
    }
    expect(css).toMatch(/:lang\(zh-Hant\)\)\s*\{\s*font-family: var\(--font-sans-hant\)/);
    expect(css).toMatch(/:lang\(zh-Hans\)\)\s*\{\s*font-family: var\(--font-sans-hans\)/);
  });

  const bodies = new Map([...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].flatMap((m) => splitList(m[1] ?? "").map((s) => [s, (m[2] ?? "").trim()] as const)));

  const WINDOWS = [":root:lang(zh-Hant)", ":root:lang(en)", ":root:lang(ja)", ":root:lang(zh-Hans)"];

  it.each(WINDOWS)("draws a Simplified Chinese subtitle line and summary title with one set of Simplified fonts under %s", (root) => {
    const line = `${root} [lang]:not(:root):is(:lang(zh-CN), :lang(zh-SG), :lang(zh-Hans))`;
    expect(bodies.get(line)).toBe("font-family: var(--font-sans-hans);");
    if (root !== ":root:lang(zh-Hans)") expect(bodies.get(`${root} .summary-h1:is(:lang(zh-CN), :lang(zh-SG), :lang(zh-Hans))`)).toBe("font-family: var(--font-sans-hans);");
    const defines = [...css.matchAll(/([^{}]+)\{([^{}]*--font-sans-hans:[^{}]*)\}/g)].flatMap((m) => splitList(m[1] ?? ""));
    expect(defines).toContain(root);
  });

  it.each([":root:lang(ja)", ":root:lang(zh-Hans)"])("gives a summary title in another Chinese that script's fonts under %s, although the title names the display font", (root) => {
    expect(bodies.get(`${root} .summary-h1:is(:lang(zh-TW), :lang(zh-HK), :lang(zh-MO), :lang(zh-Hant))`)).toBe("font-family: var(--font-sans-hant);");
    if (root === ":root:lang(ja)") expect(bodies.get(`${root} .summary-h1:is(:lang(zh-CN), :lang(zh-SG), :lang(zh-Hans))`)).toBe("font-family: var(--font-sans-hans);");
  });

  it.each([":root:lang(zh-Hant)", ":root:lang(zh-Hans)", ":root:lang(en)"])("gives a Japanese translation in the editor the Japanese fonts under %s, although the text box inherits the window's", (root) => {
    expect(bodies.get(`${root} .editor textarea:lang(ja)`)).toMatch(/^font-family: "Yu Gothic UI",/);
  });
});
