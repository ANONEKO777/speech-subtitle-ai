import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { openSeams, profileSeam } from "./seams.mjs";

describe("open seams", () => {
  it("point both logs into the shots folder by default", () => {
    const seams = openSeams("shots", {});
    expect(seams.VST_OPEN_URL_LOG).toBe(join("shots", "open-url.log"));
    expect(seams.VST_OPEN_FOLDER_LOG).toBe(join("shots", "open-folder.log"));
  });

  it("keep a log the caller already chose", () => {
    expect(openSeams("shots", { VST_OPEN_URL_LOG: "x.log", VST_OPEN_FOLDER_LOG: "y.log" })).toEqual({
      VST_OPEN_URL_LOG: "x.log",
      VST_OPEN_FOLDER_LOG: "y.log",
    });
  });
});

describe("profile seam", () => {
  it("gives a run on its own data folder a webview profile beside that folder", () => {
    const env = profileSeam({ VST_USER_DATA: "work/data/" });
    expect(env).toEqual({ WEBVIEW2_USER_DATA_FOLDER: `${resolve("work/data")}.webview2` });
  });

  it("keeps a profile the caller chose, and sets none for a run on the default data folder", () => {
    expect(profileSeam({ VST_USER_DATA: "work/data", WEBVIEW2_USER_DATA_FOLDER: "mine" })).toEqual({});
    expect(profileSeam({})).toEqual({});
  });
});
