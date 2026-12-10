/** The sentences a Linux machine with no readable graphics card hears: they name AMD, and a Windows one does not. */
import { describe, expect, it } from "vitest";
import { parseNotices, word } from "./notice";
import type { Said } from "./said";

const switchSaid = (code: string): Said => {
  const message = "This machine has no GPU; “gpu-8gb” needs 7168 MiB of VRAM.";
  const notices = parseNotices([{ code, params: { profile: "gpu-8gb", need: "7168" }, message }]);
  return { text: message, notices };
};

describe("the switch to a GPU profile on a machine with no readable card", () => {
  it("names AMD on Linux in every language, with the profile's name and the memory it needs", () => {
    const shown = {
      en: word(switchSaid("switch.noGpuLinux"), "en"),
      "zh-TW": word(switchSaid("switch.noGpuLinux"), "zh-TW"),
      "zh-CN": word(switchSaid("switch.noGpuLinux"), "zh-CN"),
      ja: word(switchSaid("switch.noGpuLinux"), "ja"),
    };
    for (const text of Object.values(shown)) {
      expect(text).toContain("AMD");
      expect(text).toContain("7168");
      expect(text).not.toContain("gpu-8gb");
    }
    expect(shown["zh-TW"]).toContain("「8 GB 顯示卡」");
  });

  it("leaves the Windows sentence as it was", () => {
    expect(word(switchSaid("switch.noGpu"), "zh-TW")).toBe(
      "這台電腦沒有 NVIDIA 顯示卡，「8 GB 顯示卡」需要 7168 MiB 的顯示記憶體。自檢會改用 CPU。",
    );
  });
});
