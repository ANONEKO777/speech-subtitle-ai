// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import { UpdateBanner } from "./UpdateBanner";
import { UpdateSection } from "./UpdateSection";
import * as update from "./update";
import { type AskBackend, WORK_POLL_MS, useUpdates } from "./useUpdates";
import { type Work, fetchBackendWork } from "./work";

vi.mock("./update", async (orig) => ({
  ...(await orig<typeof import("./update")>()),
  updateBuildInfo: vi.fn(),
  updateCheck: vi.fn(),
  updateDownload: vi.fn(),
  updateInstall: vi.fn(),
}));

const NEWER: update.Checked = { state: "available", current: "0.1.0", version: "0.2.0", notes: "Faster export." };
const BACKEND = { port: 1, token: "t" } as never;
const UNSURE_ZH = "無法確認後端是否還有工作在進行，所以這次沒有安裝。請再按一次，會重新確認。";
const UNSURE_EN = "Couldn't tell whether work is still running, so the update was not installed. Click again to check once more.";

beforeEach(() => {
  localStorage.clear();
  vi.mocked(update.updateBuildInfo).mockResolvedValue({ supported: true, current: "0.1.0" });
  vi.mocked(update.updateCheck).mockResolvedValue(NEWER);
  vi.mocked(update.updateDownload).mockResolvedValue();
  vi.mocked(update.updateInstall).mockResolvedValue();
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

function Window({ work = null, ask = null, section = false }: { work?: Work; ask?: AskBackend | null; section?: boolean }) {
  const updates = useUpdates(work, 0, ask);
  return (
    <>
      <UpdateBanner updates={updates} />
      {section && <UpdateSection updates={updates} />}
    </>
  );
}
const settle = async () => {
  for (let i = 0; i < 4; i++) await act(() => new Promise((r) => setTimeout(r, 5)));
};
const click = (id: string) => fireEvent.click(screen.getByTestId(id));

/** An ask that goes through the real fetch and parse, with the backend answering `replies` in turn. */
function backendAnswering(...replies: (() => Promise<Response>)[]): AskBackend {
  const fetch = vi.fn<() => Promise<Response>>();
  for (const reply of replies.slice(0, -1)) fetch.mockImplementationOnce(reply);
  fetch.mockImplementation(replies[replies.length - 1]!);
  vi.stubGlobal("fetch", fetch);
  return () => fetchBackendWork(BACKEND);
}
const idle = () => Promise.resolve(new Response('{"work":[]}', { status: 200 }));

describe("the last ask before the installer", () => {
  it.each([
    ["times out", () => Promise.reject(new DOMException("timed out", "TimeoutError"))],
    ["answers 500", () => Promise.resolve(new Response("{}", { status: 500 }))],
    ["answers a body that is not the work list", () => Promise.resolve(new Response("<html>oops</html>", { status: 200 }))],
    ["names a kind of work this window does not know", () => Promise.resolve(new Response('{"work":["downloading"]}', { status: 200 }))],
  ])("installs nothing when the backend %s, says why, and asks again on the next click", async (_, unsure) => {
    render(<Window ask={backendAnswering(idle, unsure, idle)} />);
    await settle();
    expect(screen.getByTestId<HTMLButtonElement>("update-banner-install").disabled).toBe(false);
    click("update-banner-install");
    await settle();
    expect(update.updateInstall).not.toHaveBeenCalled();
    expect(screen.getByTestId("update-banner-blocked").textContent).toBe(UNSURE_ZH);
    const again = screen.getByTestId<HTMLButtonElement>("update-banner-install-now");
    expect(again.disabled).toBe(false);
    fireEvent.click(again);
    await settle();
    expect(update.updateInstall).toHaveBeenCalledTimes(1);
  });

  it("installs when the connection is refused, because no backend runs to be cut off", async () => {
    render(<Window ask={backendAnswering(idle, () => Promise.reject(new TypeError("Failed to fetch")))} />);
    await settle();
    click("update-banner-install");
    await settle();
    expect(update.updateInstall).toHaveBeenCalledTimes(1);
  });

  it("still holds for the window's own work when the backend is gone", async () => {
    render(<Window work="batch" ask={backendAnswering(() => Promise.reject(new TypeError("Failed to fetch")))} />);
    await settle();
    expect(screen.getByTestId<HTMLButtonElement>("update-banner-install").disabled).toBe(true);
  });

  it("shows the work a later poll reports instead of the unanswered click's reason", async () => {
    const ask = vi.fn<AskBackend>().mockResolvedValueOnce([]).mockRejectedValueOnce(new Error("500")).mockResolvedValue(["download"]);
    render(<Window ask={ask} section />);
    await settle();
    click("update-banner-install");
    await settle();
    expect(screen.getByTestId("update-banner-blocked").textContent).toBe(UNSURE_ZH);
    await act(() => new Promise((r) => setTimeout(r, WORK_POLL_MS + 100)));
    expect(screen.getByTestId("update-banner-blocked").textContent).toContain("正在下載");
    expect(screen.getByTestId("update-install-blocked").textContent).toContain("正在下載");
    expect(screen.getByTestId<HTMLButtonElement>("update-banner-install-now").disabled).toBe(true);
    expect(update.updateInstall).not.toHaveBeenCalled();
  });

  it("says why in English, and on the settings page too", async () => {
    vi.mocked(update.updateCheck).mockResolvedValue({ state: "upToDate", current: "0.1.0" });
    render(
      <I18nProvider initial="en">
        <Window ask={backendAnswering(idle, () => Promise.resolve(new Response("{}", { status: 503 })), idle)} section />
      </I18nProvider>,
    );
    await settle();
    vi.mocked(update.updateCheck).mockResolvedValue(NEWER);
    click("update-check");
    fireEvent.click(await screen.findByTestId("update-download"));
    const install = await screen.findByTestId<HTMLButtonElement>("update-install");
    fireEvent.click(install);
    await settle();
    expect(update.updateInstall).not.toHaveBeenCalled();
    expect(screen.getByTestId("update-install-blocked").textContent).toBe(UNSURE_EN);
    expect(install.disabled).toBe(false);
  });

  it("a 200 that is not the work list rejects, so a poll keeps what the backend last said", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html/>", { status: 200 })));
    await expect(fetchBackendWork(BACKEND)).rejects.toThrow("work list");
  });

  it("a hanging backend rejects after about 3 s", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit) => new Promise((_res, rej) => init.signal?.addEventListener("abort", () => rej(init.signal?.reason)))),
    );
    const t0 = Date.now();
    await expect(fetchBackendWork(BACKEND)).rejects.toBeTruthy();
    const took = Date.now() - t0;
    expect(took).toBeGreaterThan(2800);
    expect(took).toBeLessThan(4000);
  }, 8000);
});

describe("the backend's work while a version waits", () => {
  it("keeps the hold while the backend is away, and clears it when the backend fails for good or comes back idle", async () => {
    const ask = vi.fn<AskBackend>().mockResolvedValueOnce(["download"]).mockRejectedValue(new TypeError("Failed to fetch"));
    const view = render(<Window ask={ask} />);
    await settle();
    expect(screen.getByTestId("update-banner-blocked").textContent).toContain("正在下載");
    await act(() => new Promise((r) => setTimeout(r, WORK_POLL_MS + 100)));
    expect(screen.getByTestId("update-banner-blocked").textContent).toContain("正在下載");
    view.rerender(<Window ask={null} />);
    await settle();
    expect(screen.queryByTestId("update-banner-blocked")).toBeNull();
    const again = vi.fn<AskBackend>().mockResolvedValue([]);
    view.rerender(<Window ask={again} />);
    await act(() => new Promise((r) => setTimeout(r, WORK_POLL_MS + 100)));
    expect(again).toHaveBeenCalled();
    expect(screen.queryByTestId("update-banner-blocked")).toBeNull();
  });

  it("asks a restarted backend (a new ask function) from then on", async () => {
    const old = vi.fn<AskBackend>().mockResolvedValueOnce(["selftest"]).mockRejectedValue(new TypeError("Failed to fetch"));
    const view = render(<Window ask={old} />);
    await settle();
    expect(screen.getByTestId("update-banner-blocked").textContent).toContain("自檢");
    const fresh = vi.fn<AskBackend>().mockResolvedValue([]);
    view.rerender(<Window ask={fresh} />);
    await act(() => new Promise((r) => setTimeout(r, WORK_POLL_MS + 100)));
    expect(fresh).toHaveBeenCalled();
    expect(screen.queryByTestId("update-banner-blocked")).toBeNull();
  });

  it("catches work that begins between the last poll and the click", async () => {
    const ask = vi.fn<AskBackend>().mockResolvedValueOnce([]).mockResolvedValue(["export"]);
    render(<Window ask={ask} />);
    await settle();
    click("update-banner-install");
    await settle();
    expect(update.updateInstall).not.toHaveBeenCalled();
    expect(screen.getByTestId("update-banner-blocked").textContent).toContain("匯出");
  });

  it("asks once more before the settings page's Install button installs", async () => {
    vi.mocked(update.updateCheck).mockResolvedValue({ state: "upToDate", current: "0.1.0" });
    const ask = vi.fn<AskBackend>().mockResolvedValue([]);
    render(<Window ask={ask} section />);
    await settle();
    vi.mocked(update.updateCheck).mockResolvedValue(NEWER);
    click("update-check");
    fireEvent.click(await screen.findByTestId("update-download"));
    const install = await screen.findByTestId<HTMLButtonElement>("update-install");
    expect(install.disabled).toBe(false);
    ask.mockResolvedValue(["move"]);
    fireEvent.click(install);
    await settle();
    expect(update.updateInstall).not.toHaveBeenCalled();
    expect(screen.getByTestId("update-install-blocked").textContent).toContain("搬移");
  });

  it("clears the hold when the backend's work ends, as after a failed or cancelled download", async () => {
    const ask = vi.fn<AskBackend>().mockResolvedValueOnce(["download"]).mockResolvedValue([]);
    render(<Window ask={ask} />);
    await settle();
    expect(screen.getByTestId<HTMLButtonElement>("update-banner-install").disabled).toBe(true);
    await act(() => new Promise((r) => setTimeout(r, WORK_POLL_MS + 100)));
    expect(screen.getByTestId<HTMLButtonElement>("update-banner-install").disabled).toBe(false);
  });

  it("keeps asking while the update waits downloaded", async () => {
    const ask = vi.fn<AskBackend>().mockResolvedValueOnce([]).mockResolvedValueOnce(["job"]).mockResolvedValue(["download"]);
    render(<Window ask={ask} />);
    await settle();
    click("update-banner-install");
    await screen.findByTestId("update-banner-install-now");
    await act(() => new Promise((r) => setTimeout(r, WORK_POLL_MS + 100)));
    expect(screen.getByTestId("update-banner-blocked").textContent).toContain("正在下載");
    expect(screen.getByTestId<HTMLButtonElement>("update-banner-install-now").disabled).toBe(true);
  });
});

describe("only the shown version installs", () => {
  it("a retry after a failed download checks again and stops on a newer version", async () => {
    vi.mocked(update.updateDownload).mockRejectedValueOnce("network");
    render(<Window />);
    await settle();
    click("update-banner-install");
    await screen.findByTestId("update-banner-failed");
    vi.mocked(update.updateCheck).mockResolvedValue({ ...NEWER, version: "0.3.0", notes: "Korean." });
    click("update-banner-install");
    await waitFor(() => expect(screen.getByTestId("update-banner").textContent).toContain("0.3.0"));
    expect(screen.getByTestId("update-banner-notes").textContent).toContain("Korean.");
    expect(update.updateDownload).toHaveBeenCalledTimes(1);
    expect(update.updateInstall).not.toHaveBeenCalled();
  });

  it("a re-check that says up to date closes the banner and installs nothing", async () => {
    render(<Window />);
    await settle();
    cleanup();
    render(<Window />);
    await settle();
    vi.mocked(update.updateCheck).mockResolvedValue({ state: "upToDate", current: "0.1.0" });
    click("update-banner-install");
    await settle();
    expect(screen.queryByTestId("update-banner")).toBeNull();
    expect(update.updateDownload).not.toHaveBeenCalled();
    expect(update.updateInstall).not.toHaveBeenCalled();
  });
});

describe("storage that throws", () => {
  it("read throws: the check runs, the banner shows, nothing crashes", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    render(<Window />);
    await settle();
    expect(screen.getByTestId("update-banner")).toBeTruthy();
    vi.restoreAllMocks();
  });

  it("write throws: the banner works and Skip closes it", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("quota", "QuotaExceededError");
    });
    render(<Window />);
    await settle();
    click("update-banner-skip");
    expect(screen.queryByTestId("update-banner")).toBeNull();
    vi.restoreAllMocks();
  });

  it("storage missing entirely (localStorage undefined)", async () => {
    vi.stubGlobal("localStorage", undefined);
    render(<Window />);
    await settle();
    expect(screen.getByTestId("update-banner")).toBeTruthy();
  });
});
