// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CueEditing } from "../editor/useCueEditing";
import { fresh } from "../editor/state";
import type { Cue } from "./cues";
import type { FailedKind } from "./failures";
import type { RedoEntry } from "../redorange/entries";
import { SidePanel } from "./SidePanel";

const cues: readonly Cue[] = [
  { id: 1, startMs: 0, endMs: 1000, src: "こんにちは。", lang: "ja", zh: "Hello." },
  { id: 2, startMs: 1000, endMs: 2000, src: "ありがとう。", lang: "ja", zh: "" },
  { id: 3, startMs: 2000, endMs: 3000, src: "さようなら。", lang: "ja", zh: "굿바이." },
];
const editing = {
  state: fresh(cues, []),
  editingId: null,
  refusal: null,
  failure: null,
  begin: () => undefined,
  cancel: () => undefined,
  validate: () => null,
  commit: () => Promise.resolve(true),
  undo: () => Promise.resolve(),
} as unknown as CueEditing;

const languages = [
  { code: "zh-TW", name: "Traditional Chinese", nativeName: "繁體中文（台灣）", quality: "stable" as const },
  { code: "ko", name: "Korean", nativeName: "한국어", quality: "experimental" as const },
];

function panel(over: Partial<React.ComponentProps<typeof SidePanel>> = {}) {
  const onAddTarget = vi.fn();
  render(
    <SidePanel
      backend={{ port: 1, token: "t" }}
      projectId="p"
      tab="cues"
      onTab={() => undefined}
      editing={editing}
      active={0}
      mode="both"
      marks={false}
      languages={languages}
      lang="ko"
      onLang={() => undefined}
      experimental={new Set(["ko"])}
      addable={[
        { code: "en", name: "English", nativeName: "English", experimental: false },
        { code: "zh-CN", name: "Simplified Chinese", nativeName: "简体中文", experimental: false },
      ]}
      onAddTarget={onAddTarget}
      addBlocked={null}
      onMakeSummary={() => undefined}
      summaryBlocked={null}
      failed={new Map<number, FailedKind>([[2, "empty"], [3, "english"]])}
      retranslate={{ run: { kind: "idle" }, blocked: null, onLines: () => undefined, onCancel: () => undefined }}
      summary={undefined}
      summaryDegraded={false}
      exports={[]}
      actions={[]}
      library={null}
      batch={null}
      batchBadge={null}
      status={null}
      onStatus={() => undefined}
      onSeekCue={() => undefined}
      onSeekSeconds={() => undefined}
      {...over}
    />,
  );
  return { onAddTarget };
}

afterEach(cleanup);

describe("the project view of a language the translator could not finish", () => {
  it("says how many cues failed and why, above the list", () => {
    panel();
    expect(screen.getByTestId("failed-note").dataset["count"]).toBe("2");
    const text = screen.getByTestId("failed-summary").textContent ?? "";
    expect(text).toContain("2 則字幕翻譯失敗");
    expect(text).toContain("1 則沒有한국어翻譯，已留空");
    expect(text).toContain("1 則改用英文顯示");
    expect(text).toContain("沒有通過檢查");
  });

  it("marks each failed cue in the list, and an empty one says it has no translation", () => {
    panel();
    expect(within(screen.getByTestId("cue-1")).queryByTestId("failed-mark")).toBeNull();
    expect(within(screen.getByTestId("cue-2")).getByTestId("failed-mark").dataset["kind"]).toBe("empty");
    expect(within(screen.getByTestId("cue-3")).getByTestId("failed-mark").dataset["kind"]).toBe("english");
    expect(screen.getByTestId("cue-2").querySelector(".zh")?.textContent).toBe("（沒有翻譯）");
  });

  it("shows only the failed cues on request, and all of them again after", () => {
    panel();
    fireEvent.click(screen.getByTestId("failed-filter"));
    expect(screen.queryByTestId("cue-1")).toBeNull();
    expect(screen.getByTestId("cue-2")).toBeTruthy();
    expect(screen.getByTestId("cue-3")).toBeTruthy();
    fireEvent.click(screen.getByTestId("failed-filter"));
    expect(screen.getByTestId("cue-1")).toBeTruthy();
  });

  it("shows nothing when the language has no failure, as for every Traditional Chinese project", () => {
    panel({ failed: new Map() });
    expect(screen.queryByTestId("failed-note")).toBeNull();
    expect(screen.queryByTestId("failed-mark")).toBeNull();
  });
});

describe("the languages of a project", () => {
  it("labels the experimental one in the language select", () => {
    panel();
    const options = [...(screen.getByTestId("lang-select") as HTMLSelectElement).options].map((o) => o.textContent);
    expect(options).toEqual(["繁體中文", "한국어（實驗性）"]);
  });

  it("titles the language select with the words it shows, which a narrow panel may cut", () => {
    panel();
    const select = screen.getByTestId("lang-select") as HTMLSelectElement;
    expect(select.title).toBe(select.selectedOptions[0]?.textContent);
    expect(select.title).toBe("한국어（實驗性）");
  });

  it("offers the languages it lacks, says only the translation reruns, and asks for the one picked", () => {
    const { onAddTarget } = panel();
    fireEvent.click(screen.getByTestId("add-target"));
    expect(screen.getByTestId("add-target-list").textContent).toContain("只會重新翻譯");
    expect(screen.queryByTestId("add-target-ko")).toBeNull();
    fireEvent.click(screen.getByTestId("add-target-zh-CN"));
    expect(onAddTarget).toHaveBeenCalledWith("zh-CN");
    expect(screen.queryByTestId("add-target-list")).toBeNull();
  });

  it("labels an experimental language that can still be added, with the hint", () => {
    panel({ addable: [{ code: "ko", name: "Korean", nativeName: "한국어", experimental: true }] });
    fireEvent.click(screen.getByTestId("add-target"));
    expect(screen.getByTestId("add-target-ko").textContent).toContain("實驗性");
    expect(screen.getByTestId("add-target-hint").textContent).toContain("英文");
  });

  it("cannot add a language while a job runs on the project, and the button says why", () => {
    const why = "這部影片正在處理中，等它完成後才能新增字幕語言";
    const { onAddTarget } = panel({ addBlocked: why });
    const button = screen.getByTestId("add-target") as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.title).toBe(why);
    fireEvent.click(button);
    expect(screen.queryByTestId("add-target-list")).toBeNull();
    expect(onAddTarget).not.toHaveBeenCalled();
  });

  it("offers nothing to add once the project has every language", () => {
    panel({ addable: [] });
    expect(screen.queryByTestId("add-target")).toBeNull();
  });
});

describe("asking the model to translate lines again", () => {
  const idle = { run: { kind: "idle" as const }, blocked: null, onLines: vi.fn(), onCancel: vi.fn() };

  it("asks for every failed line of the language, in list order, from the note above the list", () => {
    const onLines = vi.fn();
    panel({ retranslate: { ...idle, onLines } });
    fireEvent.click(screen.getByTestId("retranslate-failed"));
    expect(onLines).toHaveBeenCalledWith([2, 3]);
  });

  it("asks for one failed line from its row, and a line that did not fail has no such button", () => {
    const onLines = vi.fn();
    panel({ retranslate: { ...idle, onLines } });
    expect(within(screen.getByTestId("cue-1")).queryByTestId("retranslate-row")).toBeNull();
    fireEvent.click(within(screen.getByTestId("cue-3")).getByTestId("retranslate-row"));
    expect(onLines).toHaveBeenCalledWith([3]);
  });

  it("shows the request under way with a cancel, and starts no other meanwhile", () => {
    const onCancel = vi.fn();
    const run = { kind: "running" as const, ids: [2, 3], jobId: "j", done: 1, cancelling: false };
    panel({ retranslate: { ...idle, run, onCancel } });
    const status = screen.getByTestId("retranslate-status");
    expect(status.dataset["done"]).toBe("1");
    expect(screen.getByTestId("retranslate-text").textContent).toBe("正在重新翻譯：已完成 1／2 則");
    fireEvent.click(screen.getByTestId("retranslate-cancel"));
    expect(onCancel).toHaveBeenCalled();
    const all = screen.getByTestId("retranslate-failed") as HTMLButtonElement;
    expect(all.disabled).toBe(true);
    expect(all.title).toBe("正在重新翻譯字幕，完成後才能編輯。");
    expect(screen.getByTestId("cue-2").dataset["retranslating"]).toBe("true");
    expect(screen.getByTestId("cue-1").dataset["retranslating"]).toBeUndefined();
  });

  it("stops the spinner once the lines could not be read back", () => {
    const spinning = () => screen.getByTestId("retranslate-status").querySelector("svg")?.classList.contains("spin");
    panel({ retranslate: { ...idle, run: { kind: "settling", ids: [2], failed: false } } });
    expect(spinning()).toBe(true);
    cleanup();
    panel({ retranslate: { ...idle, run: { kind: "settling", ids: [2], failed: true } } });
    expect(spinning()).toBe(false);
  });

  it("says why it cannot start while the subtitles are locked", () => {
    const why = "正在重新辨識這部影片";
    panel({ retranslate: { ...idle, blocked: why } });
    const row = within(screen.getByTestId("cue-2")).getByTestId("retranslate-row") as HTMLButtonElement;
    expect([row.disabled, row.title]).toEqual([true, why]);
    expect(screen.queryByTestId("retranslate-status")).toBeNull();
  });
});

describe("recognizing a part again from the subtitle list", () => {
  const talk: readonly Cue[] = [
    { id: 1, startMs: 0, endMs: 59_000, src: "はじめに。", lang: "ja", zh: "開場。" },
    { id: 2, startMs: 151_000, endMs: 155_000, src: "つぎに。", lang: "ja", zh: "接著。" },
    { id: 3, startMs: 170_000, endMs: 175_000, src: "おわり。", lang: "ja", zh: "結束。" },
  ];
  const holed = { ...editing, state: fresh(talk, []) } as CueEditing;
  const redo = (over: Partial<RedoEntry> = {}): RedoEntry => ({ blocked: null, durationMs: 175_000, onOpen: vi.fn(), ...over });
  const order = () => [...screen.getByTestId("cue-list").children].map((row) => row.getAttribute("data-testid"));

  it("puts a row where 92 s have no subtitles, in time order, saying so in the words of the dialog, and leaves a 15 s gap alone", () => {
    panel({ editing: holed, failed: new Map(), redo: redo() });
    expect(order()).toEqual(["cue-1", "cue-hole", "cue-2", "cue-3"]);
    const row = screen.getByTestId("cue-hole");
    expect(row.textContent).toBe("0:59 到 2:31 沒有字幕，共 1 分 32 秒重新辨識這一段");
    expect(within(row).getByTestId("cue-hole-redo").textContent).toBe("重新辨識這一段");
  });

  it("opens the dialog on exactly that stretch", () => {
    const onOpen = vi.fn();
    panel({ editing: holed, failed: new Map(), redo: redo({ onOpen }) });
    fireEvent.click(screen.getByTestId("cue-hole-redo"));
    expect(onOpen).toHaveBeenCalledWith({ startMs: 59_000, endMs: 151_000 });
  });

  it("counts the stretch after the last line up to the end of the video", () => {
    panel({ editing: holed, failed: new Map(), redo: redo({ durationMs: 200_000 }) });
    expect(order()).toEqual(["cue-1", "cue-hole", "cue-2", "cue-3", "cue-hole"]);
    expect(screen.getAllByTestId("cue-hole")[1]?.textContent).toContain("2:55 到 3:20 沒有字幕，共 25 秒");
  });

  it("shows no row while the length of the video is not known, nor where the project cannot do it", () => {
    panel({ editing: holed, failed: new Map(), redo: redo({ durationMs: 0 }) });
    expect(screen.queryByTestId("cue-hole")).toBeNull();
    cleanup();
    panel({ editing: holed, failed: new Map() });
    expect(screen.queryByTestId("cue-hole")).toBeNull();
    expect(screen.queryByTestId("redo-range-open")).toBeNull();
  });

  it("hides the rows while only the failed lines are shown", () => {
    panel({ editing: holed, failed: new Map<number, FailedKind>([[2, "empty"]]), redo: redo() });
    expect(screen.getByTestId("cue-hole")).toBeTruthy();
    fireEvent.click(screen.getByTestId("failed-filter"));
    expect(order()).toEqual(["cue-2"]);
    fireEvent.click(screen.getByTestId("failed-filter"));
    expect(order()).toEqual(["cue-1", "cue-hole", "cue-2", "cue-3"]);
  });

  it("offers a button under the list, next to the hint, that opens the dialog where the player is", () => {
    const onOpen = vi.fn();
    panel({ editing: holed, failed: new Map(), redo: redo({ onOpen }) });
    const open = screen.getByTestId("redo-range-open") as HTMLButtonElement;
    expect(open.textContent).toBe("字幕漏掉或有錯？重新辨識一段");
    expect(screen.getByTestId("side-status").textContent).toBe("按兩下字幕可以編輯");
    fireEvent.click(open);
    expect(onOpen).toHaveBeenCalledWith(null);
  });

  it("disables both ways in, with the reason as the title, while something holds the video", () => {
    const why = "找不到影片檔，所以無法重新辨識。";
    panel({ editing: holed, failed: new Map(), redo: redo({ blocked: why }) });
    for (const id of ["cue-hole-redo", "redo-range-open"]) {
      const button = screen.getByTestId(id) as HTMLButtonElement;
      expect([button.disabled, button.title]).toEqual([true, why]);
    }
  });
});
