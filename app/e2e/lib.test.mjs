import { describe, expect, it } from "vitest";
import { familyOf, stillRunning } from "./lib.mjs";

const row = (pid, ppid, born, name = "x.exe") => ({ pid, ppid, born: BigInt(born), name });
const names = (rows) => rows.map((r) => r.name);

describe("the processes below the window", () => {
  const rows = [
    row(100, 1, 50, "app.exe"),
    row(200, 100, 60, "python.exe"),
    row(300, 200, 70, "llama-server.exe"),
    // Its parent had id 100 or 200 before the app and the backend took them over.
    row(400, 100, 10, "older-orphan.exe"),
    row(500, 200, 55, "orphan-older-than-the-backend.exe"),
    row(600, 400, 20, "child-of-an-orphan.exe"),
  ];

  it("leaves out a process that is older than the one holding its parent's id now", () => {
    expect(names(familyOf(rows, 100))).toEqual(["python.exe", "llama-server.exe"]);
  });

  it("has nothing for a window that is not in the list", () => {
    expect(familyOf(rows, 999)).toEqual([]);
  });

  it("does not take a new holder of a member's id for a leftover", () => {
    const family = familyOf(rows, 100);
    const later = [row(200, 1, 90, "unrelated.exe"), row(300, 200, 70, "llama-server.exe")];
    expect(names(stillRunning(family, later))).toEqual(["llama-server.exe"]);
  });
});
