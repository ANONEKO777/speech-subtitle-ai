// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { isLinuxShell, isMacShell, shellOs } from "./platform";

const shell = window as unknown as { __TAURI_INTERNALS__?: unknown };
const MAC_WEBKIT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko)";
const WEBKITGTK = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 (KHTML, like Gecko)";

afterEach(() => {
  delete shell.__TAURI_INTERNALS__;
  vi.unstubAllGlobals();
});

function onShell(separator: string, userAgent: string): void {
  shell.__TAURI_INTERNALS__ = { plugins: { path: { sep: separator } } };
  vi.stubGlobal("navigator", { ...navigator, userAgent });
}

describe("shellOs", () => {
  it("reads the path separator the shell reports", () => {
    onShell("/", MAC_WEBKIT);
    expect(isMacShell()).toBe(true);
    onShell("\\", MAC_WEBKIT);
    expect(isMacShell()).toBe(false);
    expect(shellOs()).toBe("windows");
  });

  it("tells Linux from a Mac by the web view", () => {
    onShell("/", WEBKITGTK);
    expect(shellOs()).toBe("linux");
    expect(isLinuxShell()).toBe(true);
    expect(isMacShell()).toBe(false);
  });

  it("speaks as Windows outside the shell", () => {
    vi.stubGlobal("navigator", { ...navigator, userAgent: WEBKITGTK });
    expect(shellOs()).toBe("windows");
  });
});
