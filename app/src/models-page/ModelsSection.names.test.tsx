// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Backend } from "../api/client";
import { word } from "../i18n/notice";
import type { Said } from "../i18n/said";
import { windowsInventory } from "../manage/screens.fixture";
import { ModelsSection } from "./ModelsSection";

const [model, program] = (() => {
  const { assets } = windowsInventory();
  return [assets.find((a) => a.type === "model")!, assets.find((a) => a.type === "runtime")!];
})();

vi.mock("../manage/api", async (orig) => ({
  ...(await orig<typeof import("../manage/api")>()),
  fetchInventory: () =>
    Promise.resolve({
      ...windowsInventory(),
      assets: [
        { ...model, kind: "vad", usedByProfiles: ["gpu-24gb", "cpu"] },
        { ...program, kind: "cuda", usedByProfiles: ["a-profile-from-a-newer-backend"] },
      ],
    }),
}));

const downloads = { list: [], byAsset: new Map(), refresh: () => undefined };

afterEach(cleanup);

async function row(id: string): Promise<HTMLElement> {
  render(<ModelsSection backend={{ port: 1, token: "t" } as Backend} downloads={downloads} />);
  return waitFor(() => screen.getByTestId(`inv-${id}`));
}

describe("the models table speaks of kinds and profiles in words", () => {
  it("names a model's job and the profiles that use it", async () => {
    const found = await row(model.id);
    expect(found.querySelector(".name-cell .sub")?.textContent).toBe(`模型 · 語音偵測 · ${model.license}`);
    expect([...found.querySelectorAll(".chip-tag")].map((c) => c.textContent)).toEqual(["24 GB 顯示卡", "只用 CPU"]);
  });

  it("spells a program's hardware as it is written, and keeps a profile it has no name for", async () => {
    const found = await row(program.id);
    expect(found.querySelector(".name-cell .sub")?.textContent).toBe(`執行檔 · CUDA · ${program.license}`);
    expect(found.querySelector(".chip-tag")?.textContent).toBe("a-profile-from-a-newer-backend");
  });

  it("gives each cell its column's name, for a window too narrow to line the columns up", async () => {
    const found = await row(model.id);
    const headers = [...screen.getByTestId("inv-table").querySelectorAll("th")].map((th) => th.textContent);
    const labels = [...found.querySelectorAll("td[data-label]")].map((td) => td.getAttribute("data-label"));
    expect(labels).toEqual(headers.slice(1, -1));
  });
});

describe("the reasons for a recommendation name the profile", () => {
  const said = (code: string, params: Record<string, string>, message: string): Said => ({ text: message, notices: [{ code, params, message }] });

  it("in the profile line", () => {
    const line = said("profile.line", { profile: "gpu-24gb", label: "24 GB VRAM, the default" }, "Profile:       gpu-24gb (24 GB VRAM, the default)");
    expect(word(line, "zh-TW")).toContain("設定檔：24 GB 顯示卡（");
  });

  it("in the old-driver line", () => {
    const line = said(
      "profile.driverTooOld",
      { installed: "500.0", profile: "gpu-8gb", required: "551.61" },
      "Driver:        500.0 is too old for the gpu-8gb profile. Update the NVIDIA driver to 551.61 or newer. The CUDA Toolkit is not needed.",
    );
    expect(word(line, "zh-TW")).toContain("不能使用 8 GB 顯示卡 設定檔");
  });
});
