// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import type { Locale } from "../i18n/locale";
import { SupportSection } from "./SupportSection";
import { SettingsPageAlone } from "./updateTestkit";

const target = (code: string, name: string, experimental = false) => ({ code, name, native_name: name, experimental });

/** `sources` of `GET /api/languages` on a machine without the Qwen3 files: the shape `backend/api/languages.py` writes. */
const SOURCES = [
  {
    code: "ja",
    name: "Japanese",
    native_name: "日本語",
    default_target: "zh-TW",
    available: true,
    reason: null,
    needs: [],
    engine: null,
    targets: [target("zh-TW", "Traditional Chinese (Taiwan)"), target("en", "English"), target("ko", "Korean", true), target("th", "Thai", true)],
  },
  {
    code: "ja+en",
    name: "Japanese and English",
    native_name: "日本語と英語",
    default_target: "zh-TW",
    available: false,
    reason: "missing_files",
    needs: ["gpu", "engine_files"],
    engine: "crispasr-qwen3-asr-1.7b",
    targets: [target("zh-TW", "Traditional Chinese (Taiwan)")],
  },
  {
    code: "zh",
    name: "Chinese",
    native_name: "中文",
    default_target: "en",
    available: true,
    reason: null,
    needs: [],
    engine: null,
    targets: [target("en", "English"), target("ja", "Japanese", true)],
  },
];

const BACKEND = { port: 1, token: "t" };

function answer(sources: unknown, status = 200) {
  return vi.fn((url: string) => {
    const body = url.endsWith("/api/languages") ? { sources, default: "zh-TW", languages: [] } : {};
    return Promise.resolve(new Response(JSON.stringify(body), { status }));
  });
}

function show(locale: Locale, sources: unknown = SOURCES) {
  vi.stubGlobal("fetch", answer(sources));
  render(
    <I18nProvider initial={locale}>
      <SupportSection backend={BACKEND} />
    </I18nProvider>,
  );
}

const chips = (testId: string) => within(screen.getByTestId(testId)).getAllByRole("listitem").map((li) => li.textContent);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the supported languages section", () => {
  it("lists what each video language translates into, experimental pairs apart", async () => {
    show("en");
    expect(await screen.findByTestId("langs-source-ja")).toBeTruthy();
    expect(chips("langs-supported-ja")).toEqual(["Traditional Chinese", "English"]);
    expect(chips("langs-experimental-ja")).toEqual(["Korean", "Thai"]);
    expect(chips("langs-supported-zh")).toEqual(["English"]);
    expect(chips("langs-experimental-zh")).toEqual(["Japanese"]);
    expect(screen.queryByTestId("langs-experimental-ja+en")).toBeNull();
    expect(screen.getByTestId("langs-default-zh").textContent).toBe("English");
    expect(screen.getByTestId("langs-default-ja").textContent).toBe("Traditional Chinese");
  });

  it("greys out a video language this computer cannot process, with the backend's reason", async () => {
    show("en");
    const mixed = await screen.findByTestId("langs-source-ja+en");
    expect(mixed.getAttribute("data-ready")).toBe("false");
    expect(screen.getByTestId("langs-not-ready-ja+en").textContent).toBe("Not available on this computer");
    expect(screen.getByTestId("langs-reason-ja+en").textContent).toBe("The models needed for mixed-language videos are not installed on this computer");
    expect(screen.getByTestId("langs-source-ja").getAttribute("data-ready")).toBe("true");
    expect(screen.getByTestId("langs-ready-ja").textContent).toBe("Ready on this computer");
    expect(screen.queryByTestId("langs-reason-ja")).toBeNull();
  });

  it("says that the CPU is the reason when that is what the backend says", async () => {
    show("zh-TW", SOURCES.map((s) => (s.code === "ja+en" ? { ...s, reason: "cpu" } : s)));
    expect((await screen.findByTestId("langs-reason-ja+en")).textContent).toBe("混合語言需要顯示卡，這台電腦目前以 CPU 執行");
  });

  it("names what each one needs beyond the profile", async () => {
    show("en");
    await screen.findByTestId("langs-needs-ja+en");
    expect(chips("langs-needs-ja+en")).toEqual(["A GPU (there is no CPU mode)", "The Qwen3-ASR speech engine files (the 24 GB model set installs them)"]);
    expect(screen.getByTestId("langs-needs-ja").textContent).toBe("Nothing beyond the speech model of your profile");
  });

  it("shows the ready state once the files are there", async () => {
    show("en", SOURCES.map((s) => ({ ...s, available: true, reason: null })));
    expect((await screen.findByTestId("langs-source-ja+en")).getAttribute("data-ready")).toBe("true");
    expect(screen.queryByTestId("langs-reason-ja+en")).toBeNull();
  });

  it("writes no Chinese or Japanese in an English window", async () => {
    show("en");
    const section = await screen.findByTestId("langs-section");
    await screen.findByTestId("langs-limits");
    expect(section.textContent).not.toMatch(/[　-ヿ㐀-鿿＀-￯]/);
  });

  it.each([
    ["zh-TW", "支援語言", "實驗性"],
    ["zh-CN", "支持的语言", "实验性"],
    ["ja", "対応言語", "試験的"],
    ["en", "Supported languages", "Experimental"],
  ] as const)("speaks %s", async (locale, title, experimental) => {
    show(locale);
    await screen.findByTestId("langs-source-ja");
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe(title);
    expect(within(screen.getByTestId("langs-experimental-ja")).getByText(experimental)).toBeTruthy();
  });

  it("says when the backend cannot answer", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify({ detail: "down" }), { status: 500 }))));
    render(
      <I18nProvider initial="en">
        <SupportSection backend={BACKEND} />
      </I18nProvider>,
    );
    expect((await screen.findByTestId("langs-error")).textContent).toContain("down");
    expect(screen.queryByTestId("langs-legend")).toBeNull();
  });
});

describe("the settings page", () => {
  it("opens the section from its own nav button", async () => {
    vi.stubGlobal("fetch", answer(SOURCES));
    render(
      <I18nProvider initial="en">
        <SettingsPageAlone backend={BACKEND} initial="update" />
      </I18nProvider>,
    );
    const nav = screen.getByTestId("section-languages");
    expect(nav.tagName).toBe("BUTTON");
    expect(nav.textContent).toBe("Supported languages");
    fireEvent.click(nav);
    expect(nav.getAttribute("aria-current")).toBe("page");
    expect(await screen.findByTestId("langs-section")).toBeTruthy();
  });
});
