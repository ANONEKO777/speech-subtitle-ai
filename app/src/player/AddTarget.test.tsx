// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AddTarget } from "./AddTarget";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("the menu of languages to add", () => {
  it("ends where the window ends, so a long list scrolls instead of running off it", () => {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: 150, bottom: 182, left: 0, right: 32, width: 32, height: 32, x: 0, y: 150, toJSON: () => ({}) });
    vi.stubGlobal("innerHeight", 600);
    const targets = Array.from({ length: 12 }, (_, i) => ({ code: `x${i}`, name: `x${i}`, nativeName: `x${i}`, experimental: false }));
    render(<AddTarget targets={targets} blocked={null} onAdd={() => undefined} />);
    fireEvent.click(screen.getByTestId("add-target"));
    expect(screen.getByTestId("add-target-list").style.maxHeight).toBe("406px");
  });
});
