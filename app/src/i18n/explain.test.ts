import { describe, expect, it } from "vitest";
import { explain } from "./explain";
import { t } from "./index";
import type { Locale } from "./locale";

const LOCALES: readonly Locale[] = ["en", "zh-TW", "zh-CN", "ja"];
const one = (code: string, params: Record<string, string>) => ({ text: "RAW", notices: [{ code, params, message: "RAW" }] });

const TECHNICAL: readonly (readonly [string, Record<string, string>])[] = [
  ["shell.file.unreadable", { path: "talk.mp4", error: "TECH" }],
  ["audio.probeFailed", { video: "talk.mp4", detail: "TECH" }],
  ["audio.ffmpegStopped", { video: "talk.mp4", status: "1", detail: "TECH" }],
  ["audio.ffmpegStoppedSilent", { video: "talk.mp4", status: "1" }],
  ["resolve.programMissing", { engine: "TECH", path: "TECH" }],
  ["resolve.modelMissing", { engine: "TECH", path: "TECH" }],
  ["resolve.alignerMissing", { engine: "TECH", path: "TECH" }],
  ["resolve.vadDamaged", { path: "TECH", error: "TECH" }],
  ["resolve.vadMissing", { path: "TECH" }],
  ["resolve.vadMissingHint", { path: "TECH" }],
  ["resolve.serverMissing", { path: "TECH" }],
  ["resolve.llmFileMissing", { path: "TECH" }],
  ["resolve.llmModelMissing", { model: "TECH", path: "TECH" }],
  ["server.programMissing", { path: "TECH" }],
  ["server.modelMissing", { path: "TECH" }],
];

describe.each(LOCALES)("a technical failure in %s", (locale) => {
  it.each(TECHNICAL)("%s is said without its technical text, which stays in the detail", (code, params) => {
    const shown = explain(one(code, params), locale);

    expect(shown.message).not.toMatch(/TECH|RAW|\{/);
    expect(shown.detail).not.toBeNull();
  });
});

describe("a damaged component", () => {
  it.each(LOCALES)("sends the person to Settings to repair or download it again in %s", (locale) => {
    const shown = explain(one("resolve.vadDamaged", { path: "C:/m/silero_vad.onnx", error: "Protobuf parsing failed" }), locale);

    expect(shown.settings).toBe(true);
    expect(shown.message).toBe(t(locale, "errors.componentsDamaged"));
    expect(shown.message).not.toBe(t(locale, "errors.componentsMissing"));
  });
});

describe("any other failure", () => {
  it("is said as it came, with no detail", () => {
    expect(explain({ text: "something else", notices: [] }, "en")).toEqual({ message: "something else", detail: null, settings: false });
  });

  it("keeps a refusal that wraps a missing program, which says more than missing components", () => {
    const inner = "crispasr program not found: x";
    const outer = `Japanese and English talks need the Qwen3-ASR engine, which only the 24 GB profile installs: ${inner}`;
    const shown = explain(
      { text: outer, notices: [{ code: "resolve.mixedNotInstalled", params: { detail: inner }, message: outer }, { code: "resolve.programMissing", params: { engine: "crispasr", path: "x" }, message: inner }] },
      "en",
    );

    expect(shown.message).toContain("24 GB");
    expect(shown.detail).toBeNull();
  });

  it("is said as it came when a notice lacks the file it is about", () => {
    expect(explain(one("audio.probeFailed", {}), "en").detail).toBeNull();
  });
});
