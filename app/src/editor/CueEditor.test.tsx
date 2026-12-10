// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Cue } from "../player/cues";
import { CueEditor } from "./CueEditor";
import { type Loaded, useCueEditing } from "./useCueEditing";

const cues: readonly Cue[] = [
  { id: 1, startMs: 1000, endMs: 2000, src: "こんにちは。", lang: "ja", zh: "你好。" },
  { id: 2, startMs: 3000, endMs: 4000, src: "二つ目。", lang: "ja", zh: "第二。" },
];
const loaded: Loaded = { cues, editedIds: [] };
const backend = { port: 1, token: "t" };

function Harness() {
  const editing = useCueEditing(backend, "p", "zh-TW", loaded);
  const cue = editing.state.cues[0]!;
  if (editing.editingId !== cue.id) return <button onClick={() => editing.begin(cue.id)}>edit</button>;
  return (
    <CueEditor
      cue={cue}
      marks={false}
      targetLang="zh-TW"
      hooks={{
        validate: (d) => editing.validate(cue.id, d),
        refusal: editing.refusal,
        onCommit: (d) => editing.commit(cue.id, d),
        onCancel: editing.cancel,
        onRetranslate: () => undefined,
        retranslateBlocked: null,
      }}
    />
  );
}

const reply = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, statusText: "x" }));

async function typeAndSave(fetchImpl: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(fetchImpl));
  render(<Harness />);
  fireEvent.click(screen.getByText("edit"));
  const text = await screen.findByTestId("edit-text");
  fireEvent.change(text, { target: { value: "你好嗎？" } });
  fireEvent.keyDown(text, { key: "Enter" });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("a failed save shows its reason on the cue after the person has typed", () => {
  it("422 english_changed", async () => {
    await typeAndSave(() =>
      reply(422, { detail: { message: "bad", problems: [{ id: 1, code: "english_changed", message: "m" }] } }),
    );
    expect((await screen.findByTestId("edit-error")).textContent).toBe("原文不能修改，只能改譯文和時間");
    expect(screen.getByTestId("cue-editor")).toBeTruthy();
  });

  it("409 job busy", async () => {
    const message = "job j1 is using this project";
    await typeAndSave(() => reply(409, { detail: message, notices: [{ code: "cues.jobUsing", params: { job: "j1" }, message }] }));
    expect((await screen.findByTestId("edit-error")).textContent).toBe("專案正被工作使用，暫時不能儲存（工作 j1 正在使用這個專案）");
  });

  it("409 a file that cannot be written is named, and no job is blamed", async () => {
    const path = "C:\\p\\subs.zh-TW.json";
    const message = `${path} is locked by another program.`;
    await typeAndSave(() => reply(409, { detail: { message }, notices: [{ code: "download.locked", params: { path }, message }] }));
    expect((await screen.findByTestId("edit-error")).textContent).toBe(
      `${path} 正被其他程式鎖定。請關閉占用它的程式（例如正在執行的語音辨識或 LLM 伺服器、命令列視窗，或開著那個資料夾的檔案總管視窗），然後再試一次。`,
    );
  });

  it.each([
    ["download.lockedMoving", { path: "C:\\p\\a.tmp", target: "C:\\p\\subs.zh-TW.json" }, "C:\\p\\a.tmp（要移到 C:\\p\\subs.zh-TW.json）正被其他程式鎖定。"],
    ["download.lockedUnknown", {}, "執行檔或模型的某個檔案或資料夾正被其他程式鎖定。"],
    ["download.readOnly", { path: "C:\\p\\subs.zh-TW.json" }, "C:\\p\\subs.zh-TW.json 是唯讀檔案。"],
  ])("409 %s blames no job either", async (code, params, said) => {
    await typeAndSave(() => reply(409, { detail: { message: "locked" }, notices: [{ code, params, message: "locked" }] }));
    expect((await screen.findByTestId("edit-error")).textContent?.startsWith(said)).toBe(true);
  });

  it("a failure that is not a 409 is not blamed on a job", async () => {
    await typeAndSave(() => reply(500, { detail: "disk gone" }));
    expect((await screen.findByTestId("edit-error")).textContent).toBe("disk gone");
  });

  it("network failure", async () => {
    await typeAndSave(() => Promise.reject(new TypeError("Failed to fetch")));
    expect((await screen.findByTestId("edit-error")).textContent).toContain("Failed to fetch");
  });

  it("clears the reason when the next attempt starts", async () => {
    let calls = 0;
    await typeAndSave(() => (calls++ === 0 ? reply(409, { detail: "busy" }) : new Promise<Response>(() => {})));
    await screen.findByTestId("edit-error");
    fireEvent.keyDown(screen.getByTestId("edit-text"), { key: "Enter" });
    await waitFor(() => expect(screen.queryByTestId("edit-error")).toBeNull());
  });

  it("typing on the source line says the source cannot be changed, and the draft is not sent", async () => {
    const fetchImpl = vi.fn(() => reply(200, {}));
    vi.stubGlobal("fetch", fetchImpl);
    render(<Harness />);
    fireEvent.click(screen.getByText("edit"));
    const source = await screen.findByTestId("edit-source");
    expect(source.textContent).toBe("こんにちは。");
    expect(source.getAttribute("lang")).toBe("ja");
    const reachedPlayer = vi.fn();
    window.addEventListener("keydown", reachedPlayer);
    fireEvent.keyDown(source, { key: "x" });
    window.removeEventListener("keydown", reachedPlayer);
    expect((await screen.findByTestId("edit-error")).textContent).toBe("原文不能修改，只能改譯文和時間");
    expect(fetchImpl).not.toHaveBeenCalled();
    expect(reachedPlayer).not.toHaveBeenCalled();
  });
});

/** A cue of a language whose translations the backend cuts into screens, with the screens listed. */
const paged: Loaded = {
  cues: [{ ...cues[0]!, screens: [{ startMs: 1000, endMs: 2000, zh: "old screen" }] }],
  editedIds: [],
};

function Paged() {
  const editing = useCueEditing(backend, "p", "fr", paged);
  const cue = editing.state.cues[0]!;
  return (
    <>
      <p data-testid="screens">{cue.screens?.map((s) => s.zh).join("|")}</p>
      <button onClick={() => void editing.commit(cue.id, { zh: "a new text", startMs: cue.startMs, endMs: cue.endMs })}>save</button>
      <button onClick={() => void editing.undo()}>undo</button>
    </>
  );
}

describe("an edit of a translation shown in screens", () => {
  it("reads the screens of the new text back, and an undo brings the old ones", async () => {
    const saved = {
      ...{ id: 1, start_ms: 1000, end_ms: 2000, src: "こんにちは。", lang: "ja", zh: "a new text" },
      screens: [
        { start_ms: 1000, end_ms: 1500, zh: "a new" },
        { start_ms: 1500, end_ms: 2000, zh: "text" },
      ],
    };
    vi.stubGlobal("fetch", vi.fn((url: string) => reply(200, String(url).includes("format=json") ? { cues: [saved] } : {})));
    render(<Paged />);
    fireEvent.click(screen.getByText("save"));
    await waitFor(() => expect(screen.getByTestId("screens").textContent).toBe("a new|text"));
    fireEvent.click(screen.getByText("undo"));
    await waitFor(() => expect(screen.getByTestId("screens").textContent).toBe("old screen"));
  });
});
