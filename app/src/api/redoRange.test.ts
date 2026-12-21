import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./client";
import { fetchRedoPlan, parseRedoPlan, parseRedoResult, startRedo, undoRedo } from "./redoRange";

const b = { port: 9, token: "t" };

interface Sent {
  url: string;
  method: string;
  body: unknown;
}

function backend(reply: unknown, status = 200): Sent[] {
  const sent: Sent[] = [];
  vi.stubGlobal("fetch", (url: string, init: RequestInit = {}) => {
    sent.push({ url, method: init.method ?? "GET", body: typeof init.body === "string" ? JSON.parse(init.body) : null });
    return Promise.resolve(new Response(JSON.stringify(reply), { status }));
  });
  return sent;
}

afterEach(() => vi.unstubAllGlobals());

/** The plan reply exactly as the contract writes it. */
const PLAN = {
  start_ms: 723_000,
  end_ms: 880_500,
  cues_replaced: 3,
  edits_replaced: 1,
  languages: ["zh-TW", "en"],
  summary_exists: true,
  can_undo: true,
  undo: { start_ms: 10_000, end_ms: 40_000, made_at_ms: 1_766_300_000_000 },
};

describe("the redo-range wire", () => {
  it("asks for the plan of a range in whole milliseconds and reads every field", async () => {
    const sent = backend(PLAN);
    const plan = await fetchRedoPlan(b, "p1", { startMs: 723_000.4, endMs: 880_000 });
    expect(sent).toEqual([{ url: "http://127.0.0.1:9/api/projects/p1/redo-range/plan?start_ms=723000&end_ms=880000", method: "GET", body: null }]);
    expect(plan).toEqual({
      range: { startMs: 723_000, endMs: 880_500 },
      cuesReplaced: 3,
      editsReplaced: 1,
      languages: ["zh-TW", "en"],
      summaryExists: true,
      undo: { range: { startMs: 10_000, endMs: 40_000 }, madeAtMs: 1_766_300_000_000 },
    });
  });

  it("has no undo when the backend says it cannot, whatever the undo field holds", () => {
    expect(parseRedoPlan({ ...PLAN, can_undo: false }).undo).toBeNull();
    expect(parseRedoPlan({ ...PLAN, undo: null }).undo).toBeNull();
  });

  it("refuses a plan reply without its numbers", () => {
    expect(() => parseRedoPlan({ ...PLAN, cues_replaced: undefined })).toThrow(ApiError);
    expect(() => parseRedoPlan({ ...PLAN, languages: "zh-TW" })).toThrow(ApiError);
  });

  it("carries a refusal's notices, so the window words it", async () => {
    const notice = { code: "redo.noVideo", params: {}, message: "the video file is missing" };
    backend({ detail: "the video file is missing", notices: [notice] }, 409);
    const refused = await fetchRedoPlan(b, "p1", { startMs: 0, endMs: 1000 }).catch((e: unknown) => e);
    expect(refused).toBeInstanceOf(ApiError);
    expect((refused as ApiError).status).toBe(409);
    expect((refused as ApiError).notices).toEqual([notice]);
  });

  it("starts a job with the range as the body and returns its id", async () => {
    const sent = backend({ id: "job-7", status: "queued" });
    expect(await startRedo(b, "p1", { startMs: 1000, endMs: 31_000 })).toBe("job-7");
    expect(sent).toEqual([{ url: "http://127.0.0.1:9/api/projects/p1/redo-range", method: "POST", body: { start_ms: 1000, end_ms: 31_000 } }]);
  });

  it("undoes, and tells a second undo that put nothing back", async () => {
    const sent = backend({ restored: true, start_ms: 5000, end_ms: 9000 });
    expect(await undoRedo(b, "p1")).toEqual({ range: { startMs: 5000, endMs: 9000 } });
    expect(sent[0]).toEqual({ url: "http://127.0.0.1:9/api/projects/p1/redo-range/undo", method: "POST", body: null });
    backend({ restored: false, start_ms: 5000, end_ms: 9000 });
    expect(await undoRedo(b, "p1")).toEqual({ range: null });
  });

  it("reads the final event of the job", () => {
    const data = { start_ms: 1000, end_ms: 9000, cues_before: 0, cues_after: 4, summary_stale: true, overall: 1 };
    expect(parseRedoResult(data)).toEqual({ range: { startMs: 1000, endMs: 9000 }, cuesBefore: 0, cuesAfter: 4, summaryStale: true, failedCues: {} });
    expect(parseRedoResult({ report: {} })).toBeNull();
  });

  it("reads the cues whose translation failed by language, drops empty and malformed entries, and copes with it missing", () => {
    const base = { start_ms: 1000, end_ms: 9000, cues_before: 0, cues_after: 4, summary_stale: false };
    expect(parseRedoResult({ ...base, failed_cues: { en: [3, 5], ja: [], ko: "x", de: [1, "2"] } })?.failedCues).toEqual({ en: [3, 5], de: [1] });
    expect(parseRedoResult({ ...base, failed_cues: null })?.failedCues).toEqual({});
    expect(parseRedoResult({ ...base, failed_cues: [1] })?.failedCues).toEqual({});
  });
});
