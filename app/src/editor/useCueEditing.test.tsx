// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Cue } from "../player/cues";
import { type Loaded, useCueEditing } from "./useCueEditing";
import { tZhTW } from "../i18n";

/** A save that is still out when the cues are replaced, as by a rerun of recognition or a put back. */

const backend = { port: 1, token: "t" };
let answer: (status: number) => void;
let saved: string[][];

beforeEach(() => {
  saved = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((_: string, init?: RequestInit) => {
      if (init?.method !== "PUT") return Promise.resolve(new Response(JSON.stringify({ ids: [1] })));
      saved.push((JSON.parse(String(init.body)) as { cues: { zh: string }[] }).cues.map((c) => c.zh));
      return new Promise<Response>((resolve) => (answer = (status) => resolve(new Response(JSON.stringify({ detail: "busy" }), { status }))));
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const cue = (id: number, zh: string): Cue => ({ id, startMs: id * 1000, endMs: id * 1000 + 900, src: "a", lang: "ja", zh });
const before: Loaded = { cues: [cue(1, "舊一"), cue(2, "舊二")], editedIds: [] };
const after: Loaded = { cues: [cue(1, "新一"), cue(2, "新二")], editedIds: [] };
const draft = (zh: string, id: number) => ({ zh, startMs: id * 1000, endMs: id * 1000 + 900 });

async function replacedWhileSaving() {
  const hook = renderHook(({ loaded }) => useCueEditing(backend, "p1", "zh-TW", loaded), { initialProps: { loaded: before } });
  act(() => hook.result.current.begin(1));
  let saving: Promise<boolean> | undefined;
  act(() => {
    saving = hook.result.current.commit(1, draft("手改", 1));
  });
  hook.rerender({ loaded: after });
  return { hook, finish: async (status: number) => act(async () => (answer(status), void (await saving))) };
}

describe("a save answered after the cues were read afresh", () => {
  it.each([200, 409])("leaves the new list alone when it answers %i", async (status) => {
    const { hook, finish } = await replacedWhileSaving();
    await finish(status);
    expect(hook.result.current.state.cues).toEqual(after.cues);
    expect(hook.result.current.state.undo).toEqual([]);
    expect(hook.result.current.refusal).toBeNull();
  });

  it("is never sent again, and the next save carries none of the old text", async () => {
    const { hook, finish } = await replacedWhileSaving();
    await finish(200);
    expect(saved).toEqual([["手改", "舊二"]]);
    act(() => void hook.result.current.commit(2, draft("改二", 2)));
    expect(saved.at(-1)).toEqual(["新一", "改二"]);
  });
});

describe("a save that the files refuse", () => {
  it.each([
    ["rerun.filesInUse", { folder: "C:/p", error: "held" }],
    ["rerun.swapNoSpace", { error: "disk full" }],
  ] as const)("says %s in its own words, not that the video is busy", async (code, params) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(JSON.stringify({ detail: "refused", notices: [{ code, params, message: "refused" }] }), { status: 409 }))),
    );
    const hook = renderHook(() => useCueEditing(backend, "p1", "zh-TW", before));
    act(() => hook.result.current.begin(1));
    await act(async () => void (await hook.result.current.commit(1, draft("手改", 1))));
    expect(hook.result.current.refusal).toBe(tZhTW(`notice.${code}`, { folder: "C:/p", ...params }));
  });
});
