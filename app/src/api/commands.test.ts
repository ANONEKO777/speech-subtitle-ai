// The window's tests stub `invoke`, so they pass for a command the shell never registered.
import { describe, expect, it } from "vitest";

type Files = {
  readFileSync: (path: URL, encoding: string) => string;
  readdirSync: (path: URL, options: { recursive: true }) => string[];
};
const fs = (await import("node:fs" as string)) as Files;

const source = new URL("../", import.meta.url);
const invoked = fs
  .readdirSync(source, { recursive: true })
  .map((name) => name.replace(/\\/g, "/"))
  .filter((name) => /\.tsx?$/.test(name) && !/\.test\.|Testkit|testkit/.test(name))
  .flatMap((name) => [...fs.readFileSync(new URL(name, source), "utf8").matchAll(/\binvoke(?:<[^()]*>)?\(\s*"(\w+)"/g)].map((m) => m[1]!));

const shell = fs.readFileSync(new URL("../../src-tauri/src/lib.rs", import.meta.url), "utf8");
const handler = /generate_handler!\[([^\]]*)\]/.exec(shell)?.[1] ?? "";
const registered = handler.split(",").map((entry) => entry.trim().replace(/^.*::/, ""));

describe("the commands the window invokes", () => {
  it("are found in its source", () => {
    expect(invoked).toEqual(expect.arrayContaining(["backend_ended", "update_install"]));
  });

  it("are all registered in the shell", () => {
    expect(invoked.filter((command) => !registered.includes(command))).toEqual([]);
  });
});
