// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TargetChoice, choiceSummary } from "./TargetChoice";

afterEach(cleanup);

const targets = [
  { code: "zh-TW", name: "Traditional Chinese", nativeName: "繁體中文（台灣）", experimental: false },
  { code: "zh-CN", name: "Simplified Chinese", nativeName: "简体中文", experimental: false },
  { code: "en", name: "English", nativeName: "English", experimental: false },
  { code: "ko", name: "Korean", nativeName: "한국어", experimental: true },
];

describe("the closed target control", () => {
  it("names the first language and counts the others", () => {
    expect(choiceSummary(targets, ["zh-TW"])).toBe("繁體中文");
    expect(choiceSummary(targets, ["zh-CN", "ko"])).toBe("简体中文 +1");
    expect(choiceSummary(targets, ["zh-TW", "zh-CN", "en"])).toBe("繁體中文 +2");
  });

  it("shows the count on the button itself", () => {
    render(<TargetChoice targets={targets} value={["zh-CN", "en"]} onChange={() => undefined} label="字幕語言" testid="pick" />);
    expect(screen.getByTestId("pick").textContent).toContain("简体中文 +1");
  });

  it("shows the experimental mark when a checked language is experimental, and not otherwise", () => {
    const { rerender } = render(<TargetChoice targets={targets} value={["zh-CN", "ko"]} onChange={() => undefined} label="字幕語言" testid="pick" />);
    expect(screen.getByTestId("pick-experimental").textContent).toBe("實驗性");
    rerender(<TargetChoice targets={targets} value={["zh-CN", "en"]} onChange={() => undefined} label="字幕語言" testid="pick" />);
    expect(screen.queryByTestId("pick-experimental")).toBeNull();
  });

  it("keeps the last language checked", () => {
    const onChange = vi.fn();
    render(<TargetChoice targets={targets} value={["en"]} onChange={onChange} label="字幕語言" testid="pick" />);
    fireEvent.click(screen.getByTestId("pick"));
    expect((screen.getByTestId("pick-en") as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(screen.getByTestId("pick-ko"));
    expect(onChange).toHaveBeenCalledWith(["en", "ko"]);
  });
});

describe("the open list", () => {
  const at = (top: number) =>
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top, bottom: top + 32, left: 500, right: 700, width: 200, height: 32, x: 500, y: top, toJSON: () => ({}) });
  const many = Array.from({ length: 13 }, (_, i) => ({ code: `x${i}`, name: `x${i}`, nativeName: `x${i}`, experimental: false }));
  const open = (top: number, height: number) => {
    const spy = at(top);
    vi.stubGlobal("innerHeight", height);
    render(<TargetChoice targets={many} value={["x0"]} onChange={() => undefined} label="字幕語言" testid="pick" />);
    fireEvent.click(screen.getByTestId("pick"));
    const style = screen.getByTestId("pick-list").style;
    const placed = { top: style.top, bottom: style.bottom, maxHeight: style.maxHeight };
    cleanup();
    spy.mockRestore();
    vi.unstubAllGlobals();
    return placed;
  };

  it("opens below when thirteen languages fit there", () => {
    const style = open(100, 720);
    expect(style.top).toBe("136px");
    expect(style.maxHeight).toBe("580px");
  });

  it("opens to the side with more room and scrolls inside the window when they fit on neither", () => {
    expect(open(343, 600)).toEqual({ top: "", bottom: "261px", maxHeight: "335px" });
    expect(open(150, 600)).toEqual({ top: "186px", bottom: "", maxHeight: "410px" });
  });
});
