// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EMPTY_BATCH } from "./batch/model";
import type { DownloadJob } from "./manage/types";
import { windowsView } from "./manage/screens.fixture";
import { UPDATES_KEY } from "./settings/updatePrefs";

const backend = { port: 1, token: "t" };
type Status = { kind: "starting" } | { kind: "ready"; backend: typeof backend } | { kind: "failed"; error: unknown };

const mocks = vi.hoisted(() => ({
  models: [] as { kind: string; state: string }[],
  setStatus: (_: unknown) => undefined as void,
  setJobs: (_: readonly unknown[]) => undefined as void,
  selfTest: null as { resolve: (v: null) => void } | null,
}));

vi.mock("@tauri-apps/api/core", () => ({ convertFileSrc: (p: string) => p, invoke: () => Promise.resolve(null) }));
vi.mock("./api/backend", () => ({
  watchBackend: (onStatus: (s: Status) => void) => {
    mocks.setStatus = onStatus as (s: unknown) => void;
    onStatus({ kind: "ready", backend });
    return Promise.resolve(() => undefined);
  },
  allowVideo: () => Promise.resolve(),
  watchDrops: () => Promise.resolve(() => undefined),
  openFolder: () => Promise.resolve(),
  pickFolder: () => Promise.resolve(null),
  pickVideo: () => Promise.resolve(null),
  pickVideos: () => Promise.resolve([]),
  saveExport: () => Promise.resolve(null),
}));
vi.mock("./batch/useBatch", () => ({ useBatch: () => EMPTY_BATCH }));
vi.mock("./batch/notify", () => ({ notifyWindows: () => Promise.resolve() }));
vi.mock("./summary/useSummary", () => ({ useSummary: () => null }));
vi.mock("./manage/useDownloads", async () => {
  const { useState } = await import("react");
  return {
    useDownloads: () => {
      const [list, setList] = useState<readonly unknown[]>([]);
      mocks.setJobs = setList;
      return { list, byAsset: new Map(), refresh: () => undefined };
    },
  };
});
vi.mock("./manage/api", async (orig) => {
  const job = (id: string) => ({ id, assetId: `asset-${id}`, state: "downloading", bytesDone: 1, bytesTotal: 2, speedBps: 1, resumedFrom: 0, retries: 0, note: null, failure: null });
  return {
    ...(await orig<typeof import("./manage/api")>()),
    fetchModelStates: () => Promise.resolve(mocks.models),
    fetchProfile: () => Promise.resolve(windowsView()),
    fetchLicenses: () => Promise.resolve([]),
    chooseProfile: () => Promise.resolve({}),
    downloadProfileAssets: () => Promise.resolve([job("j1")]),
    startAsset: () => Promise.resolve(job("j2")),
    runSelfTest: () => new Promise<null>((resolve) => (mocks.selfTest = { resolve })),
  };
});
vi.mock("./settings/update", async (orig) => ({
  ...(await orig<typeof import("./settings/update")>()),
  updateBuildInfo: vi.fn(() => Promise.resolve({ supported: true, current: "0.1.0" })),
  updateCheck: vi.fn(),
  updateDownload: vi.fn(() => Promise.resolve()),
  updateInstall: vi.fn(() => Promise.resolve()),
}));
import { App } from "./App";

const done = (id: string): DownloadJob => ({ id, assetId: `asset-${id}`, state: "done", bytesDone: 2, bytesTotal: 2, speedBps: 0, resumedFrom: 0, retries: 0, note: null, failure: null });

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem(UPDATES_KEY, JSON.stringify({ checkAtStart: true, lastCheckAt: Date.now(), found: { state: "available", current: "0.1.0", version: "0.2.0", notes: null } }));
  mocks.models = [];
  mocks.selfTest = null;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(new URL(url).pathname === "/api/work" ? { work: [] } : {}), { status: 200 }))),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

const install = () => screen.getByTestId<HTMLButtonElement>("update-banner-install");
const reason = () => screen.getByTestId("update-banner-blocked").textContent ?? "";
const openWizard = async () => {
  render(<App />);
  await screen.findByTestId("wizard-choose");
  await waitFor(() => expect(install().disabled).toBe(false));
};

describe("the first-run wizard holds the update install", () => {
  it("holds from the wizard's download until its self-test result, with no gap between them", async () => {
    await openWizard();
    fireEvent.click(screen.getByTestId("wizard-start"));
    await waitFor(() => expect(reason()).toContain("正在下載"));
    expect(install().disabled).toBe(true);

    act(() => mocks.setJobs([done("j1"), done("j2")]));
    await waitFor(() => expect(screen.getByTestId("wizard").getAttribute("data-step")).toBe("selftest"));
    expect(reason()).toContain("自檢");
    expect(install().disabled).toBe(true);

    await act(async () => mocks.selfTest?.resolve(null));
    await waitFor(() => expect(screen.getByTestId("wizard").getAttribute("data-step")).toBe("result"));
    expect(screen.queryByTestId("update-banner-blocked")).toBeNull();
    expect(install().disabled).toBe(false);
  });

  it("lets go when the person skips the wizard in the middle of its download", async () => {
    await openWizard();
    fireEvent.click(screen.getByTestId("wizard-start"));
    await waitFor(() => expect(install().disabled).toBe(true));
    fireEvent.click(screen.getByTestId("wizard-skip"));
    await waitFor(() => expect(screen.queryByTestId("wizard")).toBeNull());
    await waitFor(() => expect(install().disabled).toBe(false));
  });

  it("stops holding when the wizard goes away with its work unfinished, as when the backend fails for good", async () => {
    await openWizard();
    fireEvent.click(screen.getByTestId("wizard-start"));
    await waitFor(() => expect(install().disabled).toBe(true));

    act(() => mocks.setStatus({ kind: "failed", error: { text: "The backend stopped.", notices: [] } }));
    await waitFor(() => expect(screen.queryByTestId("wizard")).toBeNull());
    await waitFor(() => expect(install().disabled).toBe(false));
    expect(screen.queryByTestId("update-banner-blocked")).toBeNull();
  });
});
