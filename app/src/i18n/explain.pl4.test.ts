import { describe, expect, it } from "vitest";
import { explain } from "./explain";
import type { Locale } from "./locale";

const LOCALES: readonly Locale[] = ["en", "zh-TW", "zh-CN", "ja"];

const unreachable = "cannot reach github.com: <urlopen error [Errno 11001] getaddrinfo failed>";
const raw = "<urlopen error [Errno 11001] getaddrinfo failed>";
const reach = { code: "download.unreachable", message: unreachable, params: { host: "github.com", error: raw } };
const waiting = `No data is arriving (${unreachable}). Check the network connection. The app keeps trying (retry 3 of 10).`;
const stopped = `Download interrupted and not recovered after 10 retries (${unreachable}). The partial file is kept; start the download again to continue.`;

const OFFLINE = [
  ["while it waits", { text: waiting, notices: [{ code: "download.waiting", message: waiting, params: { reason: unreachable, attempt: "3", max: "10" } }, reach] }],
  ["when it gives up", { text: stopped, notices: [{ code: "download.interrupted", message: stopped, params: { retries: "10", reason: unreachable } }, reach] }],
] as const;

const noSound = "talk.mp4 has no audio track";
const SILENT = { text: `audio: ${noSound}`, notices: [{ code: "audio.noAudioTrack", message: noSound, params: { video: "talk.mp4" } }] };

describe.each(LOCALES)("in %s", (locale) => {
  it.each(OFFLINE)("an unreachable download is said without the system's error %s, which stays in the detail", (_when, said) => {
    const shown = explain(said, locale);

    expect(shown.message).toContain("github.com");
    expect(shown.message).not.toMatch(/urlopen|Errno|\{/);
    expect(shown.detail).toBe(raw);
  });

  it("a video with no sound is said without the step's name, which stays in the detail", () => {
    const shown = explain(SILENT, locale);

    expect(shown.message).toContain("talk.mp4");
    expect(shown.message).not.toMatch(/audio:|\{/);
    expect(shown.detail).toMatch(/^audio: /);
    expect(shown.settings).toBe(false);
  });
});

it("words the rest of an offline message in the window's language", () => {
  expect(explain(OFFLINE[0][1], "zh-TW").message).toBe("目前收不到資料（連不上 github.com）。請檢查網路連線。程式會自動重試（第 3 次，最多 10 次）。");
});
