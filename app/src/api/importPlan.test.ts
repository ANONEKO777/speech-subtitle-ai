import { describe, expect, it } from "vitest";
import type { ProjectView } from "./client";
import { planImport } from "./importPlan";
import { parseSourceTargets } from "./targets";

const of = (lang: string, keepScript = false) => ({ lang, keepScript });

const known = {
  languages: [],
  targets: parseSourceTargets([
    {
      code: "ja",
      targets: ["zh-TW", "zh-CN", "en", "ko"].map((code) => ({ code, name: code, native_name: code, experimental: code === "ko" })),
    },
    { code: "ja+en", targets: [{ code: "zh-TW", name: "x", native_name: "x", experimental: false }] },
  ]),
};
const project = (over: Partial<ProjectView>): ProjectView => ({
  id: "p",
  videoPath: "D:/a.mp4",
  translated: true,
  activeJob: null,
  activeJobKind: null,
  olderRecognition: false,
  previous: null,
  pendingRerun: null,
  activeLang: "zh-TW",
  translatedLangs: ["zh-TW"],
  source: { lang: "ja", keepScript: false },
  failedCues: {},
  summaryFailed: [],
  ...over,
});

describe("what an import does with the project of the video", () => {
  it("plays a project that has the language asked for", () => {
    expect(planImport(project({}), of("ja"), "zh-TW", known)).toEqual({ kind: "play", prefer: "zh-TW" });
  });

  it("plays a project whose lines the model is translating again, and never follows that job as an import", () => {
    const busy = project({ activeJob: "j", activeJobKind: "retranslate" });
    expect(planImport(busy, of("ja"), "zh-TW", known)).toEqual({ kind: "play", prefer: "zh-TW" });
    expect(planImport(busy, of("ja"), "en", known)).toEqual({ kind: "play", prefer: "en" });
  });

  it("plays a project as it stands when the import names no language", () => {
    expect(planImport(project({ translatedLangs: ["en"], activeLang: "en" }), null, null, known)).toEqual({ kind: "play", prefer: null });
  });

  it("translates the same video again into a language it does not have, and says only the translation reruns", () => {
    expect(planImport(project({}), of("ja"), "en", known)).toEqual({ kind: "run", source: of("ja"), target: "en", addsTarget: true });
  });

  it("uses the video language the project was made with, not the one now picked", () => {
    expect(planImport(project({}), of("en"), "ko", known)).toEqual({ kind: "run", source: of("ja"), target: "ko", addsTarget: true });
  });

  it("asks for the first language a project of a mixed talk has when the one wanted is not its own", () => {
    expect(planImport(project({ source: of("ja+en") }), of("ja+en"), "ko", known)).toEqual({ kind: "play", prefer: "zh-TW" });
  });

  it("runs a new project from the start, in the video language picked", () => {
    const fresh = project({ translated: false, translatedLangs: [], source: of("en") });
    expect(planImport(fresh, of("ja"), "ko", known)).toEqual({ kind: "run", source: of("ja"), target: "ko", addsTarget: false });
  });

  it("follows a job that is running instead of playing", () => {
    expect(planImport(project({ activeJob: "j1" }), of("ja"), "zh-TW", known).kind).toBe("run");
  });
});
