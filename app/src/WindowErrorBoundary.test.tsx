// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useEffect, useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { t } from "./i18n";
import { I18nProvider } from "./i18n/I18nProvider";
import { LOCALES } from "./i18n/locale";
import { WindowErrorBoundary } from "./WindowErrorBoundary";

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/** The shape of the bug that blanked the window: an effect whose returned value React calls as its cleanup. */
function BadCleanup() {
  useEffect(() => 1 as unknown as void, []);
  return <p>box</p>;
}

function Screen() {
  const [open, setOpen] = useState(true);
  return (
    <>
      {open && <BadCleanup />}
      <button type="button" onClick={() => setOpen(false)}>
        close
      </button>
    </>
  );
}

it.each(LOCALES)("keeps a way back in %s when a component throws, and its button reloads the window", (locale) => {
  const reload = vi.fn();
  render(
    <I18nProvider initial={locale}>
      <WindowErrorBoundary reload={reload}>
        <Screen />
      </WindowErrorBoundary>
    </I18nProvider>,
  );
  expect(screen.queryByTestId("window-failed")).toBeNull();
  fireEvent.click(screen.getByText("close"));
  const failed = screen.getByTestId("window-failed");
  expect(failed.textContent).toContain(t(locale, "errors.windowFailed"));
  expect(failed.textContent).toContain(t(locale, "errors.details"));
  const button = screen.getByTestId("window-reload");
  expect(button.textContent).toBe(t(locale, "errors.reload"));
  expect(reload).not.toHaveBeenCalled();
  fireEvent.click(button);
  expect(reload).toHaveBeenCalledOnce();
});
