import { describe, expect, it } from "vitest";
import type { LibraryItem } from "../api/library";
import type { Playlist } from "./api";
import { continueAt, entryTitle, entryViews, moved, sameName, stepInList } from "./model";

const item = (id: string, over: Partial<LibraryItem> = {}): LibraryItem => ({
  id,
  videoPath: `D:/v/${id}.mp4`,
  title: id,
  exists: true,
  langs: ["zh-TW"],
  sourceLang: "en",
  olderRecognition: false,
  rerunJob: null,
  durationS: 600,
  positionS: 0,
  openedAtMs: 0,
  ...over,
});

const list = (ids: string[], last: string | null = null): Playlist => ({
  id: "l",
  name: "Kirby",
  entries: ids.map((projectId) => ({ projectId, videoPath: `D:/v/${projectId}.mp4` })),
  last,
});

describe("a playlist over the library", () => {
  const library = [item("a"), item("b", { exists: false }), item("c"), item("d")];

  it("steps over videos that cannot play, and stops at either end", () => {
    const l = list(["a", "b", "gone", "c"]);
    expect(stepInList(l, library, "a", 1)?.id).toBe("c");
    expect(stepInList(l, library, "c", -1)?.id).toBe("a");
    expect(stepInList(l, library, "c", 1)).toBeNull();
    expect(stepInList(l, library, "a", -1)).toBeNull();
    expect(stepInList(l, library, "d", 1)).toBeNull();
  });

  it("names a video the library lost by its file", () => {
    const [gone] = entryViews(list(["gone"]), library);
    expect(gone && entryTitle(gone)).toBe("gone");
    expect(gone?.item).toBeNull();
  });

  it("continues with the video last opened, at its own place", () => {
    const watched = [item("a"), item("c", { positionS: 125 })];
    expect(continueAt(list(["a", "c"], "c"), watched)?.id).toBe("c");
  });

  it("goes on to the next video when the last one was watched to its end", () => {
    const watched = [item("a", { positionS: 595 }), item("c")];
    expect(continueAt(list(["a", "c"], "a"), watched)?.id).toBe("c");
    expect(continueAt(list(["c", "a"], "a"), watched)?.id).toBe("a");
  });

  it("starts at the first video that can play when none was opened or the last one cannot play", () => {
    expect(continueAt(list(["b", "c", "a"]), library)?.id).toBe("c");
    expect(continueAt(list(["c", "b"], "b"), library)?.id).toBe("c");
    expect(continueAt(list(["b", "gone"]), library)).toBeNull();
  });

  it("goes on from a last video whose file is gone, not back to the first", () => {
    expect(continueAt(list(["a", "b", "gone", "c"], "b"), library)?.id).toBe("c");
    expect(continueAt(list(["a", "gone", "c", "d"], "gone"), library)?.id).toBe("c");
    expect(continueAt(list(["a", "c", "b"], "b"), library)?.id).toBe("a");
  });
});

describe("moving a video", () => {
  it("puts it where it was dropped", () => {
    expect(moved(["a", "b", "c", "d"], 0, 2)).toEqual(["b", "c", "a", "d"]);
    expect(moved(["a", "b", "c", "d"], 3, 0)).toEqual(["d", "a", "b", "c"]);
    expect(moved(["a", "b"], 1, 9)).toEqual(["a", "b"]);
  });
});

it("takes two names that differ in case or outer spaces as one, as the backend does", () => {
  expect(sameName(" Kirby ", "kIRBY")).toBe(true);
  expect(sameName("Kirby 2", "Kirby")).toBe(false);
});
