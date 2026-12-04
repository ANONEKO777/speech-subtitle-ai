// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { CueEditing } from "../editor/useCueEditing";
import { fresh } from "../editor/state";
import type { Cue } from "./cues";
import { type FailedKind, translationLang } from "./failures";
import { SidePanel, type Tab } from "./SidePanel";

/** Translated text names its own language, so its characters take that language's glyphs whatever the window speaks. */
const cues: readonly Cue[] = [
  { id: 1, startMs: 0, endMs: 1000, src: "こんにちは。", lang: "ja", zh: "你好。" },
  { id: 2, startMs: 1000, endMs: 2000, src: "ありがとう。", lang: "ja", zh: "Thank you." },
  { id: 3, startMs: 2000, endMs: 3000, src: "さようなら。", lang: "ja", zh: "さようなら。" },
];

const editing = (editingId: number | null) =>
  ({
    state: fresh(cues, []),
    editingId,
    refusal: null,
    failure: null,
    begin: () => undefined,
    cancel: () => undefined,
    validate: () => null,
    commit: () => Promise.resolve(true),
    undo: () => Promise.resolve(),
  }) as unknown as CueEditing;

function panel(tab: Tab, editingId: number | null = null) {
  render(
    <SidePanel
      backend={{ port: 1, token: "t" }}
      projectId="p"
      tab={tab}
      onTab={() => undefined}
      editing={editing(editingId)}
      active={0}
      mode="both"
      marks={false}
      languages={[]}
      lang="zh-CN"
      onLang={() => undefined}
      experimental={new Set()}
      addable={[]}
      onAddTarget={() => undefined}
      addBlocked={null}
      failed={new Map<number, FailedKind>([[2, "english"]])}
      summary={"# 摘要\n\n- [00:01] 第一章\n"}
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
    />,
  );
}

const translationOf = (n: number) => screen.getByTestId(`cue-${n}`).querySelector(".zh")?.getAttribute("lang");

afterEach(cleanup);

describe("translated text carries its language", () => {
  it("marks each translation line of the cue list with the target language", () => {
    panel("cues");
    expect(translationOf(1)).toBe("zh-CN");
    expect(screen.getByTestId("cue-1").querySelector(".src")?.getAttribute("lang")).toBe("ja");
  });

  it("marks the English shown for a failed cue as English, and the speaker's own words kept in a cue as theirs", () => {
    panel("cues");
    expect(translationOf(2)).toBe("en");
    expect(translationOf(3)).toBe("ja");
  });

  it("marks the text box of the editor with the target language and the line above it with the spoken one", () => {
    panel("cues", 1);
    expect(screen.getByTestId("edit-text").getAttribute("lang")).toBe("zh-CN");
    expect(screen.getByTestId("edit-source").getAttribute("lang")).toBe("ja");
  });

  it("marks the summary with the target language", () => {
    panel("summary");
    expect(screen.getByTestId("summary").getAttribute("lang")).toBe("zh-CN");
  });

  it("gives the line under the video the same language as the cue list", () => {
    expect(translationLang(cues[0]!, "zh-CN", undefined)).toBe("zh-CN");
    expect(translationLang(cues[1]!, "zh-CN", "english")).toBe("en");
    expect(translationLang(cues[2]!, "zh-CN", undefined)).toBe("ja");
  });
});
