// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Backend } from "../api/client";
import { windowsView } from "../manage/screens.fixture";
import type { DownloadJob, JobState } from "../manage/types";
import { cancelDownload, fetchDownloads } from "../manage/api";
import { Wizard } from "./Wizard";

/** What the backend lists. A test changes it between two polls. */
const mocks = vi.hoisted(() => ({ listed: [] as DownloadJob[], started: [] as DownloadJob[] }));

vi.mock("../manage/api", async (orig) => ({
  ...(await orig<typeof import("../manage/api")>()),
  fetchProfile: vi.fn(() => Promise.resolve(windowsView())),
  fetchLicenses: vi.fn(() => Promise.resolve([])),
  chooseProfile: vi.fn(() => Promise.resolve()),
  downloadProfileAssets: vi.fn(() => Promise.resolve(mocks.started)),
  startAsset: vi.fn(() => Promise.resolve(mocks.started[0])),
  fetchDownloads: vi.fn(() => Promise.resolve([...mocks.listed])),
  cancelDownload: vi.fn(() => Promise.resolve()),
}));

const backend = { port: 1, token: "t" } as Backend;

const job = (id: string, state: JobState, bytesDone = 0, speedBps = 0): DownloadJob => ({
  id,
  assetId: `asset-${id}`,
  state,
  bytesDone,
  bytesTotal: 100_000_000,
  speedBps,
  resumedFrom: 0,
  retries: 0,
  note: null,
  failure: null,
});

const row = (id: string) => screen.getByTestId(`wizard-job-asset-${id}`);
const POLL = { timeout: 3000 };

async function download(jobs: DownloadJob[]) {
  mocks.started = jobs;
  mocks.listed = jobs;
  render(<Wizard backend={backend} onExit={() => undefined} />);
  fireEvent.click(await screen.findByTestId("wizard-start"));
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("cancelling the first run's download", () => {
  const running = [job("1", "downloading", 29_000_000, 56_100_000), job("2", "queued")];

  it("says cancelled on every row and drops both speeds, while the backend is still letting go", async () => {
    await download(running);
    await waitFor(() => expect(row("1").textContent).toContain("MB/s"), POLL);
    fireEvent.click(screen.getByTestId("wizard-cancel"));
    const asked = vi.mocked(fetchDownloads).mock.calls.length;
    await waitFor(() => expect(vi.mocked(fetchDownloads).mock.calls.length).toBeGreaterThan(asked), POLL);
    for (const id of ["1", "2"]) expect(row(id).getAttribute("data-state")).toBe("cancelled");
    expect(row("1").textContent).toContain("已取消");
    expect(screen.getByTestId("wizard-download").textContent).not.toMatch(/下載中|等待中|\/s/);
  });

  it("then follows what the backend lists: a job that finished anyway, and the bytes kept", async () => {
    await download(running);
    await waitFor(() => expect(row("1").textContent).toContain("MB/s"), POLL);
    fireEvent.click(screen.getByTestId("wizard-cancel"));
    mocks.listed = [job("1", "done", 100_000_000), job("2", "cancelled", 5_000_000)];
    await waitFor(() => expect(row("1").getAttribute("data-state")).toBe("done"), POLL);
    expect(row("2").textContent).toContain("5%");
    expect(screen.getByTestId("wizard-download").getAttribute("data-phase")).toBe("cancelled");
  });

  it("stops the jobs it started even before the first list of them has arrived", async () => {
    mocks.started = running;
    mocks.listed = [];
    render(<Wizard backend={backend} onExit={() => undefined} />);
    fireEvent.click(await screen.findByTestId("wizard-start"));
    fireEvent.click(await screen.findByTestId("wizard-cancel"));
    expect(new Set(vi.mocked(cancelDownload).mock.calls.map((c) => c[1]))).toEqual(new Set(["1", "2"]));
  });
});

describe("a download the backend cancelled without the person asking", () => {
  it("keeps showing what the other downloads really do", async () => {
    await download([job("1", "downloading", 0, 1_000_000), job("2", "queued")]);
    await waitFor(() => row("1"), POLL);
    mocks.listed = [job("1", "cancelled"), job("2", "queued")];
    await waitFor(() => expect(screen.getByTestId("wizard-download").getAttribute("data-phase")).toBe("cancelled"), POLL);
    mocks.listed = [job("1", "cancelled"), job("2", "downloading", 40_000_000, 2_000_000)];
    await waitFor(() => expect(row("2").textContent).toContain("40%"), POLL);
    expect(row("2").getAttribute("data-state")).toBe("downloading");
    expect(cancelDownload).not.toHaveBeenCalled();
  });
});

describe("a first run's download that failed", () => {
  it("keeps showing what the other downloads really do", async () => {
    await download([job("1", "downloading", 0, 1_000_000), job("2", "queued")]);
    await waitFor(() => row("1"), POLL);
    mocks.listed = [job("1", "failed"), job("2", "queued")];
    await waitFor(() => expect(screen.getByTestId("wizard-download").getAttribute("data-phase")).toBe("failed"), POLL);
    mocks.listed = [job("1", "failed"), job("2", "downloading", 40_000_000, 2_000_000)];
    await waitFor(() => expect(row("2").textContent).toContain("40%"), POLL);
    expect(screen.getByTestId("wizard-download").getAttribute("data-phase")).toBe("failed");
  });
});
