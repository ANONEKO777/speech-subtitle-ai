// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CATALOGS } from "../i18n/catalog";
import { I18nProvider } from "../i18n/I18nProvider";
import { AppIconSection } from "./AppIconSection";
import { PALETTES } from "./appIcon";

/** The shell: what it holds, what it was asked, and how the next choice ends. */
const shell = vi.hoisted(() => ({
  saved: "midnight-gold",
  asked: [] as string[],
  answer: null as null | ((id: string) => Promise<unknown[]>),
}));

vi.mock("@tauri-apps/api/core", () => ({
  invoke: async (command: string, args?: { id: string }) => {
    if (command === "app_icon") return shell.saved;
    if (command !== "set_app_icon" || !args) throw new Error(`unexpected command ${command}`);
    shell.asked.push(args.id);
    const left = shell.answer ? await shell.answer(args.id) : [];
    shell.saved = args.id;
    return left;
  },
}));

beforeEach(() => {
  shell.saved = "midnight-gold";
  shell.asked = [];
  shell.answer = null;
});
afterEach(cleanup);

const show = (locale: "en" | "zh-TW" = "en", mac = false) =>
  render(
    <I18nProvider initial={locale}>
      <AppIconSection mac={mac} />
    </I18nProvider>,
  );
const radio = (id: string) => screen.getByTestId(`icon-${id}`).querySelector("input") as HTMLInputElement;
const checked = () => PALETTES.filter((p) => radio(p.id).checked).map((p) => p.id);
const shellSays = (code: string, message: string, params: Record<string, string>) => ({ message, notices: [{ code, message, params }] });

describe("the palettes", () => {
  it("are nine, one of them the default, each with art of its own and a name in every language", () => {
    expect(PALETTES).toHaveLength(9);
    expect(PALETTES.filter((p) => p.isDefault).map((p) => p.id)).toEqual(["midnight-gold"]);
    expect(PALETTES.every((p) => p.art !== "")).toBe(true);
    expect(new Set(PALETTES.map((p) => p.art)).size).toBe(9);
    for (const [locale, catalog] of Object.entries(CATALOGS)) {
      const names = PALETTES.map((p) => catalog[p.name]);
      expect(names.every(Boolean), locale).toBe(true);
      expect(new Set(names).size, locale).toBe(9);
    }
  });
});

describe("AppIconSection", () => {
  it("offers every palette and marks the one the shell holds", async () => {
    shell.saved = "coral-gold";
    show();
    expect(screen.getAllByRole("radio")).toHaveLength(9);
    await waitFor(() => expect(checked()).toEqual(["coral-gold"]));
    expect(screen.getByTestId("icon-midnight-gold").textContent).toBe("Midnight blue and goldDefault");
  });

  it("sends a choice to the shell and says it is applied", async () => {
    show();
    await waitFor(() => expect(checked()).toEqual(["midnight-gold"]));

    fireEvent.click(radio("sky-yellow"));

    expect((await screen.findByTestId("icon-saved")).textContent).toBe("Applied.");
    expect(shell.asked).toEqual(["sky-yellow"]);
    expect(checked()).toEqual(["sky-yellow"]);
  });

  it("goes back to what the shell holds when a choice cannot be saved, in the window's language", async () => {
    shell.answer = () => Promise.reject(shellSays("shell.icon.notSaved", "Couldn't save the icon color: disk full", { error: "disk full" }));
    show("zh-TW");
    await waitFor(() => expect(checked()).toEqual(["midnight-gold"]));

    fireEvent.click(radio("sky-yellow"));

    expect((await screen.findByTestId("icon-error")).textContent).toBe("無法儲存圖示顏色：disk full");
    expect(checked()).toEqual(["midnight-gold"]);
  });

  it("keeps a saved choice and names each shortcut that kept the old icon", async () => {
    const path = "C:/Users/me/Desktop/Yimu.lnk";
    shell.answer = async () => [shellSays("shell.icon.shortcut", `Couldn't change the icon of the shortcut ${path}: Access is denied.`, { path, error: "Access is denied." })];
    show();
    await waitFor(() => expect(checked()).toEqual(["midnight-gold"]));

    fireEvent.click(radio("white-blue"));

    const left = await screen.findByTestId("icon-partly");
    expect(left.textContent).toContain(`Couldn't change the icon of the shortcut ${path}: Access is denied.`);
    expect(screen.queryByTestId("icon-saved")).toBeNull();
    expect(checked()).toEqual(["white-blue"]);
  });

  it("hands the shell the next choice only after the one before, so the last one wins", async () => {
    let finish: (left: unknown[]) => void = () => undefined;
    shell.answer = (id) => (id === "sky-yellow" ? new Promise((resolve) => (finish = resolve)) : Promise.resolve([]));
    show();
    await waitFor(() => expect(checked()).toEqual(["midnight-gold"]));

    fireEvent.click(radio("sky-yellow"));
    fireEvent.click(radio("coral-gold"));
    await waitFor(() => expect(shell.asked).toEqual(["sky-yellow"]));
    finish([]);

    await screen.findByTestId("icon-saved");
    expect(shell.asked).toEqual(["sky-yellow", "coral-gold"]);
    expect(shell.saved).toBe("coral-gold");
    expect(checked()).toEqual(["coral-gold"]);
  });

  it("says on Windows what keeps the default color, and says the Mac's own rule on a Mac", () => {
    show("en", false);
    expect(screen.getByTestId("icon-note").textContent).toContain("A pinned taskbar icon and the program file keep the default color.");
    cleanup();
    show("en", true);
    expect(screen.getByTestId("icon-note").textContent).toContain("The Dock shows this color while the app is open.");
    expect(screen.getByTestId("icon-note").textContent).not.toContain("taskbar");
  });
});
