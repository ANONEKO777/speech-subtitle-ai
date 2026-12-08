import { expect, it } from "vitest";

const fs = (await import("node:fs" as string)) as {
  readdirSync: (path: URL, options: { recursive: true }) => string[];
  readFileSync: (path: URL, encoding: string) => string;
};

const root = new URL("./", import.meta.url);
const sources = fs
  .readdirSync(root, { recursive: true })
  .map((name) => name.replaceAll("\\", "/"))
  .filter((name) => /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name));

/**
 * An effect whose arrow returns an expression hands that value to React as its cleanup. WebView2's
 * `scrollIntoView` returns a Promise, React called it on unmount, and the throw blanked the window.
 * Only a block body or a cleanup arrow (`() => () => ...`) may follow, and never `async`.
 */
const RISKY_EFFECT = /\buse(?:Layout|Insertion)?Effect\(\s*(?:async\b[^,]*|\(\)\s*=>(?!\s*(?:\{|\(\)\s*=>))[^\n]*)/g;

it("gives every effect a block body or a cleanup arrow, so no returned value becomes its cleanup", () => {
  const risky = sources.flatMap((name) =>
    [...fs.readFileSync(new URL(name, root), "utf8").matchAll(RISKY_EFFECT)].map((m) => `${name}: ${m[0].trim()}`),
  );
  expect(risky).toEqual([]);
});
