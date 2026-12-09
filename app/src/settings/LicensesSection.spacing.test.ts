import { describe, expect, it } from "vitest";
import { CATALOGS } from "../i18n/catalog";

/* each of these follows the licence's Latin name, which is a link, so the sentence brings its own space */
describe("the FFmpeg notice keeps a space after the licence name", () => {
  it.each(["en", "zh-TW", "zh-CN", "ja"] as const)("in %s", (locale) => {
    for (const key of ["lic.ffmpeg.b", "lic.ffmpegInApp.b"] as const) expect(CATALOGS[locale][key], key).toMatch(/^ \S/);
  });
});
