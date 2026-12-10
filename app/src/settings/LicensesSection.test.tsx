// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Backend } from "../api/client";
import * as api from "../manage/api";
import { LicensesSection, PROJECT_URL } from "./LicensesSection";

vi.mock("../manage/api", async (orig) => ({
  ...(await orig<typeof import("../manage/api")>()),
  fetchLicenses: vi.fn(() => Promise.resolve([])),
  fetchFfmpegInApp: vi.fn(() => Promise.resolve(false)),
  openUrl: vi.fn(() => Promise.resolve()),
}));

const backend = { port: 1, token: "t" } as Backend;

const shell = window as unknown as { __TAURI_INTERNALS__?: unknown };

afterEach(() => {
  delete shell.__TAURI_INTERNALS__;
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("LicensesSection", () => {
  it("names the AGPL source address and the FFmpeg LGPL notice", () => {
    render(<LicensesSection backend={backend} />);
    expect(screen.getByTestId("project-source-link").textContent).toBe(PROJECT_URL);
    expect(screen.getByTestId("ffmpeg-notice").textContent).toContain("LGPL-3.0-or-later");
  });

  // a table cell made a flex box stops short of the row's height, and its divider no longer lines up with the others
  it("lays the links out in a box inside the table cell", async () => {
    vi.mocked(api.fetchLicenses).mockResolvedValueOnce([
      { id: "m", type: "model", version: "1", license: "MIT", licenseUrl: "https://x", parts: [], sourceUrl: "https://y" },
    ]);
    render(<LicensesSection backend={backend} />);
    const cell = (await screen.findByTestId("lic-m-link")).closest("td");
    expect(cell?.className).toBe("");
    expect(cell?.firstElementChild?.className).toBe("links");
  });

  it("hands a link to the app to open and never opens it in the page when the app refuses", async () => {
    vi.mocked(api.openUrl).mockRejectedValueOnce(new Error("not a host this app opens"));
    const open = vi.spyOn(window, "open");
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    render(<LicensesSection backend={backend} />);
    fireEvent.click(screen.getByTestId("project-source-link"));
    await vi.waitFor(() => expect(console.error).toHaveBeenCalled());
    expect(api.openUrl).toHaveBeenCalledWith(PROJECT_URL);
    expect(open).not.toHaveBeenCalled();
  });

  const onAMac = async (inApp: boolean): Promise<HTMLElement> => {
    shell.__TAURI_INTERNALS__ = { plugins: { path: { sep: "/" } } };
    vi.mocked(api.fetchFfmpegInApp).mockResolvedValueOnce(inApp);
    render(<LicensesSection backend={backend} />);
    return screen.findByTestId("ffmpeg-notice");
  };

  it("says the Mac app carries an LGPL-2.1 FFmpeg, links its source, and names no Homebrew", async () => {
    const notice = await onAMac(true);
    expect(notice.textContent).toContain("LGPL-2.1-or-later");
    expect(notice.textContent).toContain("Contents/Resources");
    expect(notice.textContent).not.toMatch(/Homebrew|LGPL-3|ffmpeg\.exe|DLL/);
    expect([...notice.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
      "https://spdx.org/licenses/LGPL-2.1-or-later.html",
      "https://github.com/FFmpeg/FFmpeg/tree/8dca1586f468bfcbb78ae3ed618af1361d9f140a",
    ]);
  });

  it("keeps naming Homebrew for a Mac build that carries no FFmpeg", async () => {
    const notice = await onAMac(false);
    expect(notice.textContent).toContain("Homebrew");
    expect(notice.textContent).not.toContain("LGPL-2.1-or-later");
  });

  it("claims nothing about FFmpeg on a Mac before the backend has answered, or when it cannot", () => {
    shell.__TAURI_INTERNALS__ = { plugins: { path: { sep: "/" } } };
    vi.mocked(api.fetchFfmpegInApp).mockRejectedValueOnce(new Error("no answer"));
    render(<LicensesSection backend={backend} />);
    expect(screen.queryByTestId("ffmpeg-notice")).toBeNull();
  });

  it("says the Linux app carries the LGPL-3.0 FFmpeg in its ffmpeg folder, with source and build scripts", () => {
    shell.__TAURI_INTERNALS__ = { plugins: { path: { sep: "/" } } };
    vi.stubGlobal("navigator", { ...navigator, userAgent: "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15" });
    render(<LicensesSection backend={backend} />);
    const notice = screen.getByTestId("ffmpeg-notice");
    expect(notice.textContent).toContain("/usr/lib/Yimu");
    expect(notice.textContent).not.toMatch(/Homebrew|ffmpeg\.exe|DLL|Contents\/Resources/);
    expect([...notice.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
      "https://spdx.org/licenses/LGPL-3.0-or-later.html",
      "https://github.com/FFmpeg/FFmpeg/tree/8dca1586f468bfcbb78ae3ed618af1361d9f140a",
      "https://github.com/BtbN/FFmpeg-Builds",
    ]);
    expect(api.fetchFfmpegInApp).not.toHaveBeenCalled();
  });
});
