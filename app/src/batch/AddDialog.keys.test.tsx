// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AddDialog, rowsFor } from "./AddDialog";

const target = (code: string, nativeName: string) => ({ code, name: code, nativeName, experimental: false });
const languages = {
  defaultCode: "zh-TW",
  languages: [
    { code: "zh-TW", name: "Traditional Chinese", nativeName: "繁體中文（台灣）", quality: "stable" as const },
    { code: "zh-CN", name: "Simplified Chinese", nativeName: "简体中文", quality: "stable" as const },
  ],
  unavailable: {},
  targets: { en: [target("zh-TW", "繁體中文（台灣）"), target("zh-CN", "简体中文")] },
};

const onClose = vi.fn();
const behind = vi.fn();

function Screen() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" data-testid="opener" onClick={() => setOpen(true)}>
        open
      </button>
      {open && (
        <AddDialog
          backend={{ port: 1, token: "t" }}
          languages={languages}
          initial={rowsFor(["D:/a.mp4"], ["zh-TW"], "en")}
          onClose={() => {
            onClose();
            setOpen(false);
          }}
          onAdded={() => undefined}
        />
      )}
    </>
  );
}

function openDialog(): HTMLElement {
  vi.stubGlobal("fetch", () => Promise.resolve(new Response("{}", { status: 503 })));
  window.addEventListener("keydown", behind);
  render(<Screen />);
  const opener = screen.getByTestId("opener");
  opener.focus();
  fireEvent.click(opener);
  return screen.getByTestId("add-dialog");
}

const key = (name: string, shiftKey = false) => fireEvent.keyDown(document.activeElement!, { key: name, shiftKey });

afterEach(() => {
  window.removeEventListener("keydown", behind);
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("the add dialog and the keyboard", () => {
  it("takes the focus, and Escape closes it and gives the focus back", () => {
    const dialog = openDialog();
    expect(dialog.contains(document.activeElement)).toBe(true);
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    key("Escape");
    expect(onClose).toHaveBeenCalledOnce();
    expect(screen.queryByTestId("add-dialog")).toBeNull();
    expect(document.activeElement).toBe(screen.getByTestId("opener"));
  });

  it("keeps Tab inside and lets no key reach the screen behind", () => {
    const dialog = openDialog();
    const first = screen.getByTestId("add-close");
    const buttons = [...dialog.querySelectorAll<HTMLButtonElement>("button:not(:disabled)")];
    const last = buttons.at(-1)!;
    last.focus();
    key("Tab");
    expect(document.activeElement).toBe(first);
    key("Tab", true);
    expect(document.activeElement).toBe(last);
    key(" ");
    expect(behind).not.toHaveBeenCalled();
  });

  it("closes only the language list on the first Escape", () => {
    openDialog();
    const choice = screen.getByTestId("add-default-lang");
    choice.focus();
    fireEvent.click(choice);
    expect(screen.queryByTestId("add-default-lang-list")).not.toBeNull();
    key("Escape");
    expect(screen.queryByTestId("add-default-lang-list")).toBeNull();
    expect(onClose).not.toHaveBeenCalled();
    key("Escape");
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("puts the focus back on the language button when Escape closes the list from inside", () => {
    openDialog();
    const choice = screen.getByTestId("add-default-lang");
    fireEvent.click(choice);
    screen.getByTestId("add-default-lang-zh-CN").focus();
    key("Escape");
    expect(document.activeElement).toBe(choice);
  });

  it("still hears Escape after the row that held the focus is removed", () => {
    const dialog = openDialog();
    const remove = dialog.querySelector<HTMLButtonElement>('[data-testid="add-row"] > button.icon-button')!;
    remove.focus();
    fireEvent.click(remove);
    expect(dialog.contains(document.activeElement)).toBe(true);
    key("Escape");
    expect(onClose).toHaveBeenCalledOnce();
  });
});
