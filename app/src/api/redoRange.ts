import type { TimeRange } from "../rangeburn/timeline";
import { ApiError, type Backend, asRecord, call } from "./client";

/** What recognizing a part again would replace, as the backend plans it. `range` is the chosen part widened to whole cues. */
export interface RedoPlan {
  readonly range: TimeRange;
  readonly cuesReplaced: number;
  readonly editsReplaced: number;
  /** The finished translations whose lines in the part are made again. */
  readonly languages: readonly string[];
  readonly summaryExists: boolean;
  /** The part done last, which one undo puts back, or null. */
  readonly undo: { readonly range: TimeRange; readonly madeAtMs: number } | null;
}

/** What a finished job changed. */
export interface RedoResult {
  readonly range: TimeRange;
  readonly cuesBefore: number;
  readonly cuesAfter: number;
  readonly summaryStale: boolean;
  /** By language code, the new cues whose translation failed. Languages that all succeeded are left out. */
  readonly failedCues: Readonly<Record<string, readonly number[]>>;
}

const num = (o: Record<string, unknown> | null, key: string): number | null => (typeof o?.[key] === "number" ? o[key] : null);

function rangeOf(o: Record<string, unknown> | null): TimeRange | null {
  const startMs = num(o, "start_ms");
  const endMs = num(o, "end_ms");
  return startMs === null || endMs === null ? null : { startMs, endMs };
}

export function parseRedoPlan(body: unknown): RedoPlan {
  const o = asRecord(body);
  const range = rangeOf(o);
  const cuesReplaced = num(o, "cues_replaced");
  const editsReplaced = num(o, "edits_replaced");
  if (!o || !range || cuesReplaced === null || editsReplaced === null || !Array.isArray(o["languages"])) throw new ApiError(500, "unexpected redo plan reply");
  const undo = asRecord(o["undo"]);
  const undoRange = rangeOf(undo);
  const madeAtMs = num(undo, "made_at_ms");
  return {
    range,
    cuesReplaced,
    editsReplaced,
    languages: o["languages"].filter((l): l is string => typeof l === "string"),
    summaryExists: o["summary_exists"] === true,
    undo: o["can_undo"] === true && undoRange && madeAtMs !== null ? { range: undoRange, madeAtMs } : null,
  };
}

/** The data of the job's `done` event, or null when it is not a redo's. */
export function parseRedoResult(data: unknown): RedoResult | null {
  const o = asRecord(data);
  const range = rangeOf(o);
  const cuesBefore = num(o, "cues_before");
  const cuesAfter = num(o, "cues_after");
  if (!range || cuesBefore === null || cuesAfter === null) return null;
  return { range, cuesBefore, cuesAfter, summaryStale: o?.["summary_stale"] === true, failedCues: failedCuesOf(o?.["failed_cues"]) };
}

function failedCuesOf(value: unknown): Record<string, readonly number[]> {
  const failed: Record<string, readonly number[]> = {};
  for (const [lang, ids] of Object.entries(asRecord(value) ?? {})) {
    const found = Array.isArray(ids) ? ids.filter((id): id is number => typeof id === "number") : [];
    if (found.length > 0) failed[lang] = found;
  }
  return failed;
}

const query = (r: TimeRange) => `start_ms=${Math.round(r.startMs)}&end_ms=${Math.round(r.endMs)}`;

export async function fetchRedoPlan(b: Backend, projectId: string, range: TimeRange): Promise<RedoPlan> {
  return parseRedoPlan(await call(b, `/api/projects/${projectId}/redo-range/plan?${query(range)}`));
}

/** Starts recognizing `range` again and returns the job id. */
export async function startRedo(b: Backend, projectId: string, range: TimeRange): Promise<string> {
  const body = JSON.stringify({ start_ms: Math.round(range.startMs), end_ms: Math.round(range.endMs) });
  const o = asRecord(await call(b, `/api/projects/${projectId}/redo-range`, { method: "POST", body }));
  if (typeof o?.["id"] !== "string") throw new ApiError(500, "unexpected job reply");
  return o["id"];
}

/** Puts back the subtitles the last redo replaced. `range` is null when there was nothing to put back. */
export async function undoRedo(b: Backend, projectId: string): Promise<{ readonly range: TimeRange | null }> {
  const o = asRecord(await call(b, `/api/projects/${projectId}/redo-range/undo`, { method: "POST" }));
  return { range: o?.["restored"] === true ? rangeOf(o) : null };
}
