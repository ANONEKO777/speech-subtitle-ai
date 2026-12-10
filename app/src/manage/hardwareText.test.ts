import { describe, expect, it } from "vitest";
import { t as translate, tZhTW, type Translate } from "../i18n";
import { chipOrGpu, deviceLabel, isCpuProfile, isLinux, isMac } from "./hardwareText";
import { parseProfileView } from "./parse";
import { profileBlurb, profileName } from "./profileText";
import { PROFILE_IDS } from "./types";

const mac = {
  platform: "macos-arm64",
  chip: "Apple M3 Pro",
  gpu_name: null,
  vram_mib: null,
  driver_version: null,
  ram_mib: 36864,
  disk_free_mib: 500000,
};
const pc = { ...mac, platform: "win-x64", chip: null, gpu_name: "RTX 4090", vram_mib: 24564, driver_version: "596.36" };

const option = (id: string) => ({
  id,
  label: id,
  recommend_cloud: id === "apple-cpu",
  fits_hardware: true,
  active: id === "metal-32gb",
  recommended: id === "metal-32gb",
  missing: [],
  download_bytes: 0,
  asr_model: "whisper",
  llm_model: "qwen3-8b",
});

const macView = (hardware: object) => ({
  hardware,
  vc_runtime_missing: false,
  recommended: { id: "metal-32gb", label: "Metal 32 GB", why: "fits" },
  active: { id: "metal-32gb", label: "Metal 32 GB", source: "recommended", device: "metal" },
  profiles: ["metal-32gb", "metal-32gb-parallel", "metal-16gb", "apple-cpu"].map(option),
  fallback: null,
});

describe("hardware text", () => {
  it("shows the chip on a Mac and the graphics card on a PC", () => {
    const hw = parseProfileView(macView(mac)).hardware;
    expect(isMac(hw)).toBe(true);
    expect(chipOrGpu(hw, tZhTW)).toEqual({ label: "晶片", value: "Apple M3 Pro" });
    const pcHw = parseProfileView({ ...macView(pc), recommended: { id: "gpu-24gb", label: "x", why: "y" }, active: { id: "gpu-24gb", label: "x", source: "user", device: "cuda" }, profiles: [] }).hardware;
    expect(chipOrGpu(pcHw, tZhTW)).toEqual({ label: "顯示卡", value: "RTX 4090" });
  });

  it("does not claim an NVIDIA card is missing on a Mac with no chip name", () => {
    const hw = parseProfileView(macView({ ...mac, chip: null })).hardware;
    expect(chipOrGpu(hw, tZhTW).value).not.toContain("NVIDIA");
  });

  it("calls Metal the GPU and only an unknown device the CPU", () => {
    expect(deviceLabel("cuda", tZhTW)).toBe("GPU");
    expect(deviceLabel("metal", tZhTW)).toBe("GPU（Metal）");
    expect(deviceLabel("cpu", tZhTW)).toBe("CPU");
  });

  it("reads a Mac profile view, whose profile ids the page used to reject", () => {
    const view = parseProfileView(macView(mac));
    expect(view.active.id).toBe("metal-32gb");
    expect(view.profiles.map((p) => p.id)).toEqual(["metal-32gb", "metal-32gb-parallel", "metal-16gb", "apple-cpu"]);
  });

  it("has a name, a blurb and a CPU flag for every profile id", () => {
    for (const id of PROFILE_IDS) {
      expect(profileName(id, tZhTW).length).toBeGreaterThan(0);
      expect(profileBlurb(id, tZhTW).length).toBeGreaterThan(0);
    }
    expect(PROFILE_IDS.filter(isCpuProfile)).toEqual(["cpu", "apple-cpu"]);
  });

  it("says AMD as well as NVIDIA on Linux, where the GPU path is Vulkan, and nowhere else", () => {
    const pcView = (hardware: object) =>
      parseProfileView({ ...macView(hardware), recommended: { id: "gpu-24gb", label: "x", why: "y" }, active: { id: "gpu-24gb", label: "x", source: "user", device: "vulkan" }, profiles: [] }).hardware;
    const none = { ...pc, gpu_name: null, vram_mib: null, driver_version: null };
    const linux = pcView({ ...none, platform: "linux-x64" });
    const windows = pcView(none);
    expect(isLinux(linux)).toBe(true);
    expect(isLinux(windows)).toBe(false);
    for (const locale of ["en", "zh-TW", "zh-CN", "ja"] as const) {
      const t: Translate = (key, ...args) => translate(locale, key, ...args);
      const onLinux = [profileBlurb("gpu-24gb", t, true), profileBlurb("cpu", t, true), chipOrGpu(linux, t).value];
      for (const text of onLinux) expect(text, `${locale}: ${text}`).toMatch(/AMD|Radeon/);
      const elsewhere = [profileBlurb("gpu-24gb", t), profileBlurb("cpu", t), chipOrGpu(windows, t).value];
      for (const text of elsewhere) expect(text, `${locale}: ${text}`).not.toMatch(/AMD|Radeon/);
    }
  });
});
