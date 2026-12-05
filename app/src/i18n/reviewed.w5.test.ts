import { describe, expect, it } from "vitest";
import { CATALOGS, type Key } from "./catalog";

/**
 * The zh-CN and ja text of the last full reading, an agent's second pass and not a native speaker's.
 * A pinned entry that changes fails here until someone reads the new text and runs
 * `W5_REVIEWED=write npx vitest run src/i18n/reviewed.w5.test.ts`. A key added after that reading is
 * a machine translation, and does not fail here.
 */
const FIXTURE = new URL("./reviewed.w5.json", import.meta.url);
const LOCALES = ["zh-CN", "ja"] as const;
type Reviewed = Record<(typeof LOCALES)[number], Record<string, string>>;

const current = (): Reviewed =>
  Object.fromEntries(LOCALES.map((locale) => [locale, Object.fromEntries(Object.keys(CATALOGS.en).sort().map((k) => [k, CATALOGS[locale][k as Key]]))])) as Reviewed;

const fs = (await import("node:fs" as string)) as { readFileSync: (path: URL, encoding: string) => string; writeFileSync: (path: URL, text: string) => void };
const WRITE = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env["W5_REVIEWED"] === "write";
if (WRITE) fs.writeFileSync(FIXTURE, JSON.stringify(current(), null, 1) + "\n");
const reviewed = JSON.parse(fs.readFileSync(FIXTURE, "utf8")) as Reviewed;

describe.each(LOCALES)("reviewed %s text", (locale) => {
  it("holds no control character, a newline apart", () => {
    const control = /[\u0000-\u0009\u000b-\u001f\u007f-\u009f]/;
    expect(Object.entries(reviewed[locale]).filter(([, text]) => control.test(text)).map(([key]) => key)).toEqual([]);
  });

  it("is unchanged since the last full reading", () => {
    const now = current()[locale];
    const changed = Object.entries(reviewed[locale]).filter(([key, text]) => key in now && now[key] !== text);
    expect(changed.map(([key]) => key)).toEqual([]);
  });
});
