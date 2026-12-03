// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Backend } from "../api/client";
import { I18nProvider } from "../i18n/I18nProvider";
import type { UiLanguage } from "../i18n/locale";
import fixture from "../i18n/notices.w4b2.fixture.json";
import { parseNotices } from "../i18n/said";
import type { MoveStatus, SettingsView } from "../manage/types";
import { StorageCard } from "./StorageCard";

const mocks = vi.hoisted(() => ({ warnings: [] as unknown[], move: null as unknown }));

vi.mock("../api/backend", () => ({ pickFolder: () => Promise.resolve(null) }));
vi.mock("../manage/api", async (orig) => ({
  ...(await orig<typeof import("../manage/api")>()),
  fetchSettings: () =>
    Promise.resolve({ uiLanguage: "zh-TW", llm: {}, consentText: "", problem: null, storage: { userData: "C:/u", modelsDir: "C:/m", customModelsDir: null } } as unknown as SettingsView),
  fetchInventory: () => Promise.resolve({ assets: [] }),
  fetchMove: () => Promise.resolve(mocks.move),
  setModelsDir: () => Promise.resolve({ warnings: mocks.warnings }),
}));

const backend = { port: 1, token: "t" } as Backend;
const sent = (key: "storage.unmoved" | "move.couldNotRemove") => ({ text: fixture[key].text, notices: parseNotices(fixture[key].notices) });
const idle: MoveStatus = { state: "idle", target: null, filesTotal: 0, filesDone: 0, bytesTotal: 0, bytesDone: 0, error: null, warnings: [] };

afterEach(cleanup);

const show = async (ui: UiLanguage) => {
  render(
    <I18nProvider initial={ui}>
      <StorageCard backend={backend} onChanged={() => undefined} />
    </I18nProvider>,
  );
  await waitFor(() => expect(screen.getByTestId("models-dir").textContent).toBe("C:/m"));
};

describe("StorageCard words what the backend warns about, in the language of the window", () => {
  const changeFolderOnly = async () => {
    fireEvent.change(screen.getByTestId("models-dir-input"), { target: { value: "E:/vst-models" } });
    fireEvent.click(screen.getByTestId("models-dir-change"));
    fireEvent.click(await screen.findByTestId("models-dir-only"));
    return screen.findByTestId("models-dir-warning");
  };

  it("the warning after a folder change that leaves models behind", async () => {
    mocks.move = idle;
    mocks.warnings = [sent("storage.unmoved")];
    await show("zh-TW");
    expect((await changeFolderOnly()).textContent).toBe(fixture["storage.unmoved"].zh);
    cleanup();
    await show("en");
    expect((await changeFolderOnly()).textContent).toBe(fixture["storage.unmoved"].text);
  });

  it("a warning the move itself raised", async () => {
    mocks.move = { ...idle, state: "running", target: "F:/new", filesTotal: 3, filesDone: 1, bytesTotal: 2, bytesDone: 1, warnings: [sent("move.couldNotRemove")] };
    await show("zh-TW");
    const status = await screen.findByTestId("move-status");
    expect(status.textContent).toContain(fixture["move.couldNotRemove"].zh);
    expect(status.textContent).not.toContain("could not remove");
  });
});
