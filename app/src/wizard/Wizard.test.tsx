// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Backend } from "../api/client";
import { licenses, macView, windowsView } from "../manage/screens.fixture";
import { parseJob } from "../manage/parse";
import type { DownloadJob, ProfileView } from "../manage/types";
import { Wizard } from "./Wizard";

const mocks = vi.hoisted(() => ({ view: null as ProfileView | null, jobs: [] as DownloadJob[] }));

vi.mock("../manage/api", async (orig) => ({
  ...(await orig<typeof import("../manage/api")>()),
  fetchProfile: vi.fn(() => Promise.resolve(mocks.view)),
  fetchLicenses: vi.fn(() => Promise.resolve(licenses)),
  chooseProfile: vi.fn(() => Promise.resolve()),
  downloadProfileAssets: vi.fn(() => Promise.resolve(mocks.jobs)),
  startAsset: vi.fn(() => Promise.resolve(mocks.jobs[0])),
}));
vi.mock("../manage/useDownloads", () => ({ useDownloads: () => ({ list: mocks.jobs, byAsset: new Map(), refresh: () => undefined }) }));

const backend = { port: 1, token: "t" } as Backend;

async function choose(view: ProfileView, licensed = true): Promise<HTMLElement> {
  mocks.view = view;
  render(<Wizard backend={backend} onExit={() => undefined} />);
  await waitFor(() => screen.getByTestId("wizard-choose"));
  if (licensed) await waitFor(() => screen.getByTestId("wizard-license-whisper-large-v3-turbo"));
  return screen.getByTestId("wizard-choose");
}

afterEach(cleanup);

describe("the wizard's profile step", () => {
  it("reads as it always did on Windows", async () => {
    const text = (await choose(windowsView())).textContent;
    expect(text).toMatchInlineSnapshot(`"RTX 4090 · 顯示記憶體 24.0 GB · 驅動 596.36記憶體 64.0 GB · 磁碟可用 488 GB建議使用 24 GB 顯示卡 設定檔。你也可以改選下面另外兩個。24 GB 顯示卡建議適合 RTX 4090 這類 24 GB 顯示卡，語音辨識與翻譯都用 GPU。8 GB 顯示卡適合 8 GB 顯示卡，語音辨識與翻譯輪流用 GPU，LLM 的內容長度較短。只用 CPU沒有可用的 NVIDIA 顯示卡時使用，全部用處理器，速度慢很多。會下載的項目項目大小授權whisper-large-v3-turbo模型1.49 GBMITwhispercpp-b5454-win-cuda執行檔458 MBMITwhispercpp-b5454-win-cpu執行檔，GPU 失敗時改用 CPU 的備援8.58 MB—共 1.95 GB，磁碟可用 488 GB下載並開始略過，之後在設定裡處理"`);
    expect(screen.getByTestId("wizard-recommended").textContent).toContain("另外兩個");
    expect(screen.getByTestId("wizard-assets-title").textContent).toBe("會下載的項目");
  });

  it("lists the runtime a Mac builds for itself without a size and says where the script is", async () => {
    await choose(macView());
    const row = screen.getByTestId("wizard-asset-whispercpp-b5454-macos-metal").textContent ?? "";
    expect(row).toContain("在這台 Mac 上自行建置");
    expect(row).toContain("scripts/mac/build_whisper_cli.sh");
    expect(row).toContain("docs/MACOS.md");
    expect(row).not.toContain("0 B");
    expect(screen.getByTestId("wizard-asset-llama-b8000-macos-metal").textContent).toContain("38.1 MB");
    expect(screen.getByTestId("wizard-recommended").textContent).toContain("另外三個");
    expect(screen.getByTestId("wizard-total").textContent).toContain("共 1.53 GB");
    expect(screen.getByTestId("wizard-start").textContent).toBe("下載並開始");
    expect(screen.getByTestId("wizard-assets-title").textContent).toBe("要下載或自行建置的項目");
  });

  it("says nothing is left to download when the only missing program is the one the Mac builds", async () => {
    const view = macView();
    const profiles = view.profiles.map((p) => ({ ...p, missing: p.missing.filter((m) => m.localBuild), downloadBytes: 0 }));
    await choose({ ...view, profiles }, false);
    expect(screen.getByTestId("wizard-total").textContent).toContain("沒有要下載的項目");
    expect(screen.getByTestId("wizard-start").textContent).toBe("開始自檢");
    expect(screen.getByTestId("wizard-assets-title").textContent).toBe("要自行建置的項目");
  });
});

describe("a download that gets no data", () => {
  it("says why and that it keeps trying, once, while the job is still running", async () => {
    const reason = "cannot reach offline.invalid: <urlopen error getaddrinfo failed>";
    const message = `No data is arriving (${reason}). Check the network connection. The app keeps trying (retry 1 of 10).`;
    mocks.jobs = [
      parseJob({
        id: "j1", asset_id: "whisper-large-v3-turbo", state: "downloading", bytes_done: 0, bytes_total: 10, speed_bps: 0, resumed_from: 0, retries: 1, failure: null,
        note: message,
        note_notices: [
          { code: "download.waiting", params: { reason, attempt: "1", max: "10" }, message },
          { code: "download.unreachable", params: { host: "offline.invalid", error: "<urlopen error getaddrinfo failed>" }, message: reason },
        ],
      }),
    ];
    await choose(windowsView(), false);
    fireEvent.click(screen.getByTestId("wizard-start"));
    const said = await screen.findByTestId("wizard-waiting");
    const detail = said.querySelector("details");
    expect(detail?.querySelector("summary")?.textContent).toBe("技術細節");
    expect(detail?.textContent).toContain("<urlopen error getaddrinfo failed>");
    expect(detail?.open).toBe(false);
    detail?.remove();
    expect(said.textContent).toBe("目前收不到資料（連不上 offline.invalid）。請檢查網路連線。程式會自動重試（第 1 次，最多 10 次）。");
    expect(screen.getByTestId("wizard-download").textContent?.split("目前收不到資料").length).toBe(2);
    mocks.jobs = [];
  });
});

describe("a disk that is too small for the download", () => {
  it("warns in the bar that stays on screen with the start button, with both sizes", async () => {
    const view = windowsView();
    await choose({ ...view, hardware: { ...view.hardware, diskFreeMib: 300 } });
    const warning = screen.getByTestId("wizard-disk-warning");
    expect(warning.parentElement).toBe(screen.getByTestId("wizard-start").parentElement);
    expect(warning.textContent).toContain("磁碟空間可能不夠");
    expect(warning.textContent).toContain("共 1.95 GB，磁碟可用 300 MB");
  });
});

