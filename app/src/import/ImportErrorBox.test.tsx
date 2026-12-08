// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { ImportErrorBox } from "./ImportErrorBox";

afterEach(() => {
  cleanup();
  delete (Element.prototype as Partial<Element>).scrollIntoView;
});

function Host() {
  const [open, setOpen] = useState(true);
  return <div data-testid="host">{open && <ImportErrorBox occasion={1} message="m" detail={null} onSettings={null} onClose={() => setOpen(false)} />}</div>;
}

it("closes without taking the window down when scrollIntoView returns a promise, as WebView2 does", () => {
  const scrolled = vi.fn(() => Promise.resolve());
  Element.prototype.scrollIntoView = scrolled as unknown as Element["scrollIntoView"];
  render(<Host />);
  expect(scrolled).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByTestId("error-close"));
  expect(screen.getByTestId("host")).toBeTruthy();
  expect(screen.queryByTestId("error")).toBeNull();
});
