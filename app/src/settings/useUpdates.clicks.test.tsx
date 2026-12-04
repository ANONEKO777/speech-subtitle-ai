// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { UpdateBanner } from "./UpdateBanner";
import { UpdateSection } from "./UpdateSection";
import * as update from "./update";
import { type AskBackend, useUpdates } from "./useUpdates";

vi.mock("./update", async (orig) => ({
  ...(await orig<typeof import("./update")>()),
  updateBuildInfo: vi.fn(),
  updateCheck: vi.fn(),
  updateDownload: vi.fn(),
  updateInstall: vi.fn(),
}));

beforeEach(() => {
  localStorage.clear();
  vi.mocked(update.updateBuildInfo).mockResolvedValue({ supported: true, current: "0.1.0" });
  vi.mocked(update.updateCheck).mockResolvedValue({ state: "available", current: "0.1.0", version: "0.2.0", notes: null });
  vi.mocked(update.updateDownload).mockResolvedValue();
  vi.mocked(update.updateInstall).mockResolvedValue();
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function Window({ ask }: { ask: AskBackend | null }) {
  const updates = useUpdates(null, 0, ask);
  return (
    <>
      <UpdateBanner updates={updates} />
      <UpdateSection updates={updates} />
    </>
  );
}
const settle = async () => {
  for (let i = 0; i < 4; i++) await act(() => new Promise((r) => setTimeout(r, 5)));
};
const idle: AskBackend = () => Promise.resolve([]);
async function open(ask: AskBackend | null = idle) {
  render(<Window ask={ask} />);
  await settle();
}
/** Clicks the buttons in one tick, before React draws what the first click changed. */
async function clickTogether(...ids: string[]) {
  const buttons = ids.map((id) => screen.getByTestId(id));
  act(() => buttons.forEach((b) => b.click()));
  await settle();
}

describe("two clicks in one tick", () => {
  it.each([
    ["the banner's button twice", ["update-banner-install", "update-banner-install"]],
    ["the banner's button and the settings section's", ["update-banner-install", "update-download"]],
  ])("download once and install once: %s", async (_, ids) => {
    await open();
    await clickTogether(...ids);
    expect(update.updateDownload).toHaveBeenCalledTimes(1);
    expect(update.updateInstall).toHaveBeenCalledTimes(1);
  });

  it("download once from the settings section, and install once when both views are clicked", async () => {
    await open();
    await clickTogether("update-download", "update-download");
    expect(update.updateDownload).toHaveBeenCalledTimes(1);
    await clickTogether("update-install", "update-banner-install-now");
    expect(update.updateInstall).toHaveBeenCalledTimes(1);
  });
});

it("a click while the last ask of an earlier one still runs does nothing", async () => {
  let answer = (): void => {};
  const held = new Promise<[]>((done) => (answer = () => done([])));
  const ask = vi.fn<AskBackend>().mockResolvedValue([]);
  await open(ask);
  ask.mockReturnValue(held);
  await clickTogether("update-banner-install");
  const asked = ask.mock.calls.length;
  await clickTogether("update-banner-install-now");
  expect(ask.mock.calls.length).toBe(asked);
  answer();
  await settle();
  expect(update.updateInstall).toHaveBeenCalledTimes(1);
});

it("the click after a failed install tries again", async () => {
  vi.mocked(update.updateInstall).mockRejectedValueOnce({ message: "no", notices: [] });
  await open();
  await clickTogether("update-banner-install");
  expect(screen.getByTestId("update-banner-failed").textContent).toBe("no");
  await clickTogether("update-banner-install");
  expect(update.updateInstall).toHaveBeenCalledTimes(2);
});
