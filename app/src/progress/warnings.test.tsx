// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { BatchPanel } from "../batch/BatchPanel";
import { EMPTY_BATCH, parseItem } from "../batch/model";
import { chipOrGpu } from "../manage/hardwareText";
import { parseProfileView } from "../manage/parse";
import { tZhTW } from "../i18n";
import fixture from "../i18n/notices.f5.fixture.json";
import { ProgressBar } from "./ProgressBar";
import { WAITING, reduceJob } from "./job";

afterEach(cleanup);

const { text, notices, zh } = fixture["run.gpuUnchecked"];
const wire = { warnings: [text], warnings_notices: notices };

describe("a job that runs on the CPU because the graphics card could not be checked", () => {
  it("keeps the warning of the first status event while the job waits and runs", () => {
    const waiting = reduceJob(WAITING, "status", { status: "queued", ...wire });
    const running = reduceJob(reduceJob(waiting, "status", { status: "running" }), "progress", { step: "asr", fraction: 0.5, overall: 0.3 });

    for (const view of [waiting, running]) {
      render(<ProgressBar view={view} target="繁體中文" />);
      expect(screen.getByTestId("job-warning").textContent).toBe(zh);
      cleanup();
    }
  });

  it("shows nothing for a job without one", () => {
    render(<ProgressBar view={reduceJob(WAITING, "status", { status: "queued" })} target="繁體中文" />);
    expect(screen.queryByTestId("job-warning")).toBeNull();
  });

  it("says it on the row of a batch item", () => {
    const item = parseItem({ id: "a", video_path: "C:/v/talk.mp4", target_lang: "zh-TW", state: "running", ...wire })!;

    render(<BatchPanel backend={{ port: 1, token: "t" }} batch={{ ...EMPTY_BATCH, loaded: true, items: [item] }} languages={[]} onOpen={() => undefined} onAdd={() => undefined} onError={() => undefined} />);

    expect(screen.getByTestId("qwarning-a").textContent).toBe(zh);
  });

  it("does not call the card absent on the hardware page", () => {
    const hardware = { platform: "win-x64", chip: null, gpu_name: null, vram_mib: null, driver_version: null, ram_mib: 1, disk_free_mib: 1, gpu_probe_failed: true };
    const view = parseProfileView({ hardware, vc_runtime_missing: false, recommended: { id: "cpu", label: "CPU", why: "" }, active: { id: "cpu", label: "CPU", source: "recommended", device: "cpu" }, profiles: [], fallback: null });

    expect(chipOrGpu(view.hardware, tZhTW).value).toBe("無法檢查顯示卡");
  });
});
