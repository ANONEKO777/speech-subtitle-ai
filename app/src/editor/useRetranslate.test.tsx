// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Cue } from "../player/cues";
import { type Loaded, useCueEditing } from "./useCueEditing";
import { useRetranslate } from "./useRetranslate";

class Stream {
  static all: Stream[] = [];
  readonly listeners = new Map<string, (e: MessageEvent<string>) => void>();
  onerror: (() => void) | null = null;
  closed = false;
  constructor(readonly url: string) {
    Stream.all.push(this);
  }
  addEventListener(name: string, listener: (e: MessageEvent<string>) => void) {
    this.listeners.set(name, listener);
  }
  close() {
    this.closed = true;
  }
  emit(name: string, data: unknown) {
    this.listeners.get(name)?.({ data: JSON.stringify(data) } as MessageEvent<string>);
  }
}

const backend = { port: 1, token: "t" };
const cue = (id: number, zh: string): Cue => ({ id, startMs: id * 1000, endMs: id * 1000 + 900, src: `line ${id}`, lang: "ja", zh });
const loaded: Loaded = { cues: [cue(1, "一"), cue(2, ""), cue(3, "三")], editedIds: [] };
let onDisk: Cue[];
let calls: string[];
let puts: string[][];
let jobStatus: string;
let jobScript: string[];
let readFails: number;

beforeEach(() => {
  Stream.all = [];
  onDisk = [...loaded.cues];
  calls = [];
  puts = [];
  jobStatus = "done";
  jobScript = [];
  readFails = 0;
  vi.stubGlobal("EventSource", Stream);
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push(`${method} ${url.replace(/^https?:\/\/[^/]+/, "")}`);
      const json = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body)));
      if (url.includes("/retranslate")) return json({ id: "j1" });
      if (url.includes("/cancel")) return json({});
      if (url.endsWith("/api/jobs/j1") || url.includes("/api/jobs/j1?")) {
        const step = jobScript.shift();
        if (step === "fail") return Promise.reject(new TypeError("Failed to fetch"));
        return json({ status: step ?? jobStatus });
      }
      if (url.includes("/subtitles") && method === "GET" && readFails > 0) {
        readFails -= 1;
        return Promise.reject(new TypeError("Failed to fetch"));
      }
      if (url.includes("/edits")) return json({ ids: onDisk.filter((c, i) => c.zh !== loaded.cues[i]?.zh).map((c) => c.id) });
      if (method === "PUT") {
        const sent = (JSON.parse(String(init?.body)) as { cues: { zh: string }[] }).cues.map((c) => c.zh);
        puts.push(sent);
        onDisk = onDisk.map((c, i) => ({ ...c, zh: sent[i] ?? c.zh }));
        return json({});
      }
      return json({ cues: onDisk.map((c) => ({ id: c.id, start_ms: c.startMs, end_ms: c.endMs, src: c.src, lang: c.lang, zh: c.zh })) });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function useBoth() {
  const editing = useCueEditing(backend, "p1", "zh-TW", loaded);
  const [said, setSaid] = useState<string[]>([]);
  const again = useRetranslate(backend, "p1", "zh-TW", editing.adopt, (m) => setSaid((s) => [...s, m]));
  return { editing, again, said };
}

async function started(ids: number[]) {
  const hook = renderHook(useBoth);
  act(() => hook.result.current.again.start(ids));
  expect(hook.result.current.again.run.kind).toBe("starting");
  await waitFor(() => expect(Stream.all).toHaveLength(1));
  return { hook, stream: Stream.all[0]! };
}

describe("translating lines again from the player", () => {
  it("follows the job and takes the saved lines as one change that undo puts back", async () => {
    const { hook, stream } = await started([2, 3]);
    expect(calls).toContain("POST /api/projects/p1/retranslate");
    expect(hook.result.current.again.run.kind).toBe("waiting");
    act(() => stream.emit("status", { status: "running" }));
    act(() => stream.emit("progress", { done: 1, total: 2, cue: 2 }));
    expect(hook.result.current.again.run).toMatchObject({ kind: "running", done: 1 });
    onDisk = [cue(1, "一"), cue(2, "新二"), cue(3, "新三")];
    await act(async () => stream.emit("done", { lines: [{ id: 2, result: "changed" }, { id: 3, result: "changed" }] }));
    await waitFor(() => expect(hook.result.current.again.run.kind).toBe("idle"));
    expect(stream.closed).toBe(true);
    const { state } = hook.result.current.editing;
    expect(state.cues.map((c) => c.zh)).toEqual(["一", "新二", "新三"]);
    expect([...state.edited].sort()).toEqual([2, 3]);
    expect(state.undo).toHaveLength(1);
    expect(hook.result.current.said).toEqual(["2 則已重新翻譯。按 Ctrl+Z 可以復原。"]);
    await act(async () => hook.result.current.editing.undo());
    expect(puts).toEqual([["一", "", "三"]]);
    expect(hook.result.current.editing.state.cues.map((c) => c.zh)).toEqual(["一", "", "三"]);
  });

  it("says a line kept as it was and changes nothing", async () => {
    const { hook, stream } = await started([2]);
    await act(async () => stream.emit("done", { lines: [{ id: 2, result: "kept", error: "x" }] }));
    await waitFor(() => expect(hook.result.current.again.run.kind).toBe("idle"));
    expect(hook.result.current.editing.state.undo).toEqual([]);
    expect(hook.result.current.said).toEqual(["1 則模型的回答沒有通過檢查，維持原樣。"]);
  });

  it("cancels the job and says that nothing changed", async () => {
    const { hook, stream } = await started([2]);
    act(() => hook.result.current.again.cancel());
    expect(hook.result.current.again.run).toMatchObject({ cancelling: true });
    await waitFor(() => expect(calls).toContain("POST /api/jobs/j1/cancel"));
    act(() => stream.emit("cancelled", {}));
    await waitFor(() => expect(hook.result.current.again.run.kind).toBe("idle"));
    expect(hook.result.current.said).toEqual(["已取消重新翻譯，字幕沒有改變。"]);
  });

  it("asks for nothing more while a request is under way", async () => {
    const { hook } = await started([2]);
    act(() => hook.result.current.again.start([3]));
    expect(calls.filter((c) => c.includes("/retranslate"))).toHaveLength(1);
  });

  it("keeps edits blocked until the saved lines were read back, then takes them", async () => {
    const { hook, stream } = await started([2]);
    onDisk = [cue(1, "一"), cue(2, "新二"), cue(3, "三")];
    readFails = 2;
    await act(async () => stream.emit("done", { lines: [{ id: 2, result: "changed" }] }));
    expect(hook.result.current.again.run).toMatchObject({ kind: "settling", failed: false });
    expect(hook.result.current.editing.state.cues[1]?.zh).toBe("");
    await waitFor(() => expect(hook.result.current.again.run.kind).toBe("idle"), { timeout: 4000 });
    expect(hook.result.current.editing.state.cues.map((c) => c.zh)).toEqual(["一", "新二", "三"]);
    expect(hook.result.current.said).toEqual(["1 則已重新翻譯。按 Ctrl+Z 可以復原。"]);
  });

  it("stays blocked and says so when the saved lines cannot be read back", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { hook, stream } = await started([2]);
      readFails = 99;
      await act(async () => stream.emit("done", { lines: [{ id: 2, result: "changed" }] }));
      await act(async () => vi.advanceTimersByTimeAsync(10_000));
      expect(hook.result.current.again.run).toMatchObject({ kind: "settling", failed: true });
      expect(hook.result.current.said).toEqual([expect.stringContaining("可能已經重新翻譯並存檔")]);
      expect(hook.result.current.said[0]).not.toContain("Failed to fetch");
      act(() => hook.result.current.again.start([3]));
      expect(calls.filter((c) => c.includes("/retranslate"))).toHaveLength(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("reads the lines again when the stream is lost, once the job is over", async () => {
    const { hook, stream } = await started([2, 3]);
    act(() => stream.emit("status", { status: "running" }));
    onDisk = [cue(1, "一"), cue(2, "新二"), cue(3, "新三")];
    await act(async () => stream.onerror?.());
    await waitFor(() => expect(hook.result.current.again.run.kind).toBe("idle"));
    expect(stream.closed).toBe(true);
    expect(calls).toContain("GET /api/jobs/j1");
    expect(hook.result.current.editing.state.cues.map((c) => c.zh)).toEqual(["一", "新二", "新三"]);
    expect([...hook.result.current.editing.state.edited].sort()).toEqual([2, 3]);
    expect(hook.result.current.said).toEqual(["和背景服務的連線中斷過，已重新讀取字幕。"]);
  });

  it("keeps showing the job and lets it be cancelled while the stream is lost and the job still runs", async () => {
    const { hook, stream } = await started([2, 3]);
    act(() => stream.emit("status", { status: "running" }));
    act(() => stream.emit("progress", { done: 1, total: 2, cue: 2 }));
    jobStatus = "running";
    await act(async () => stream.onerror?.());
    await waitFor(() => expect(calls.filter((c) => c === "GET /api/jobs/j1").length).toBeGreaterThan(0));
    expect(hook.result.current.again.run).toMatchObject({ kind: "running", done: 1, cancelling: false });
    expect(calls.filter((c) => c.includes("/subtitles"))).toEqual([]);
    act(() => hook.result.current.again.cancel());
    await waitFor(() => expect(calls).toContain("POST /api/jobs/j1/cancel"));
    expect(hook.result.current.again.run).toMatchObject({ kind: "running", cancelling: true });
    onDisk = [cue(1, "一"), cue(2, "新二"), cue(3, "三")];
    jobStatus = "cancelled";
    await waitFor(() => expect(hook.result.current.again.run.kind).toBe("idle"), { timeout: 4000 });
    expect(hook.result.current.editing.state.cues[1]?.zh).toBe("新二");
  });

  it("keeps following a job that still runs when transient errors are spread over a long wait", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { hook, stream } = await started([2]);
      act(() => stream.emit("status", { status: "running" }));
      jobScript = ["fail", "running", "fail", "running", "fail", "running", "fail", "running", "fail", "running", "done"];
      onDisk = [cue(1, "一"), cue(2, "新二"), cue(3, "三")];
      await act(async () => stream.onerror?.());
      await act(async () => vi.advanceTimersByTimeAsync(30_000));
      expect(hook.result.current.again.run.kind).toBe("idle");
      expect(hook.result.current.editing.state.cues[1]?.zh).toBe("新二");
      expect(hook.result.current.said).toEqual(["和背景服務的連線中斷過，已重新讀取字幕。"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("stops following the job when the window leaves the screen", async () => {
    const { hook, stream } = await started([2]);
    jobStatus = "running";
    await act(async () => stream.onerror?.());
    await waitFor(() => expect(calls.filter((c) => c === "GET /api/jobs/j1").length).toBeGreaterThan(0));
    hook.unmount();
    const seen = calls.length;
    await new Promise((r) => setTimeout(r, 2500));
    expect(calls.length).toBeLessThanOrEqual(seen + 1);
  });

  it("reads the asked lines back when a finished job's lines cannot be understood", async () => {
    const { hook, stream } = await started([2]);
    onDisk = [cue(1, "一"), cue(2, "新二"), cue(3, "三")];
    await act(async () => stream.emit("done", { lines: "nonsense" }));
    await waitFor(() => expect(hook.result.current.again.run.kind).toBe("idle"));
    expect(hook.result.current.editing.state.cues[1]?.zh).toBe("新二");
    expect(hook.result.current.said).toEqual(["已重新讀取字幕。"]);
  });

  it("says the lines the model did not get to", async () => {
    const { hook, stream } = await started([2, 3]);
    onDisk = [cue(1, "一"), cue(2, "新二"), cue(3, "三")];
    await act(async () =>
      stream.emit("done", { lines: [{ id: 2, result: "changed" }, { id: 3, result: "not_done", error: "gone" }] }),
    );
    await waitFor(() => expect(hook.result.current.again.run.kind).toBe("idle"));
    expect(hook.result.current.said).toEqual(["1 則已重新翻譯，1 則還沒翻譯，因為模型停止回應了。按 Ctrl+Z 可以復原。"]);
  });
});
