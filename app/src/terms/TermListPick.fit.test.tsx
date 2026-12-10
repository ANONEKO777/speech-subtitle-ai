// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TermList } from "../api/termLists";
import { I18nProvider } from "../i18n/I18nProvider";
import { TermListPick } from "./TermListPick";

/**
 * jsdom has no layout, so the popover's place is faked: it sits where the button does plus whatever `translate` the
 * window gave it, which is how the browser would report it. The numbers are those of the real 960 px window.
 */

vi.mock("../api/backend", () => ({ pickTextFile: () => Promise.resolve(null), saveExport: () => Promise.resolve(null) }));

const LISTS: readonly TermList[] = [{ id: "a", name: "Games", langs: ["en"], entries: [] }];
const WIDTH = 320;
let view = { width: 960, height: 700 };
let buttonLeft = 734;

beforeEach(() => {
  view = { width: 960, height: 700 };
  buttonLeft = 734;
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify({ conflicts: [] }), { status: 200 }))));
  Object.defineProperty(document.documentElement, "clientWidth", { configurable: true, get: () => view.width });
  Object.defineProperty(document.documentElement, "clientHeight", { configurable: true, get: () => view.height });
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    if (this.dataset["testid"] !== "term-pick-popover") return new DOMRect();
    const shift = Number.parseFloat(this.style.translate || "0");
    return new DOMRect(buttonLeft + shift, 44, WIDTH, 360);
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function open() {
  render(
    <I18nProvider initial="en">
      <TermListPick backend={{ port: 1, token: "t" }} library={{ lists: LISTS, error: null, reload: () => undefined }} choice={{ lists: [], prefer: {} }} onChange={() => undefined} targets={["en"]} onManage={() => undefined} />
    </I18nProvider>,
  );
  fireEvent.click(screen.getByTestId("term-pick"));
  return screen.getByTestId("term-pick-popover");
}
const place = (pop: HTMLElement) => {
  const { left, right } = pop.getBoundingClientRect();
  return { left, right };
};

describe("the term list popover stays inside the window", () => {
  it("is moved left when its right edge would pass the window", () => {
    const { left, right } = place(open());
    expect(right).toBeLessThanOrEqual(view.width - 8);
    expect(left).toBeGreaterThanOrEqual(8);
  });

  it("stays where it is when it fits", () => {
    buttonLeft = 100;
    const pop = open();
    expect(pop.style.translate).toBe("");
    expect(place(pop).left).toBe(100);
  });

  it("moves back inside after the window is made narrower while it is open", () => {
    buttonLeft = 500;
    const pop = open();
    expect(place(pop).right).toBe(820);
    view = { ...view, width: 700 };
    fireEvent(window, new Event("resize"));
    expect(place(pop).right).toBeLessThanOrEqual(700 - 8);
  });

  it("keeps its top edge in view and scrolls inside when the window is short", () => {
    view = { width: 960, height: 300 };
    const pop = open();
    expect(pop.style.getPropertyValue("--term-pop-room")).toBe("248px");
  });
});
