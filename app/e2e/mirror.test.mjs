import { readFileSync, rmSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { REGISTRY, startMirror, writeMirrors } from "./mirror.mjs";

const registry = JSON.parse(readFileSync(REGISTRY, "utf8"));
const downloadable = [...registry.models, ...registry.runtimes].filter((e) => e.url !== null).map((e) => e.url);
const userData = mkdtempSync(join(tmpdir(), "vst-mirror-"));
let mirror;

beforeAll(async () => {
  mirror = await startMirror({ modelsDir: userData, zipDir: userData });
});
afterAll(async () => {
  await mirror.close();
  rmSync(userData, { recursive: true, force: true });
});

describe("the storage.json the mirror writes", () => {
  it("maps every download address, each an https one the backend accepts, and nothing for a program built on the machine", () => {
    writeMirrors(userData, mirror);
    const { mirrors } = JSON.parse(readFileSync(join(userData, "storage.json"), "utf8"));
    expect(Object.keys(mirrors).filter((k) => !k.startsWith("https://"))).toEqual([]);
    expect(Object.keys(mirrors).sort()).toEqual([...new Set(downloadable)].sort());
  });
});
