import { ApiError, type Backend, asRecord, call } from "./client";
import { type Said, saidField } from "../i18n/said";

/** What a deletion of one video loses and leaves, as the backend finds it now. */
export interface DeletionFacts {
  /** Null when the record names no video. */
  readonly videoPath: string | null;
  readonly videoExists: boolean;
  /** False when the record cannot be used, and the rest comes from the file names. */
  readonly readable: boolean;
  readonly subtitleLangs: readonly string[];
  /** Recognized speech, with or without a translation. */
  readonly transcript: boolean;
  readonly editedLines: number;
  readonly unreadableEdits: boolean;
  readonly summaryLangs: readonly string[];
  /** Languages with a translation that did not finish. */
  readonly unfinishedLangs: readonly string[];
  /** Copies of damaged files that the app put aside. */
  readonly setAside: number;
  /** The previous version that running recognition again kept. A date of 0 is not known. */
  readonly backup: { readonly madeAtMs: number; readonly langs: readonly string[]; readonly editedLines: number; readonly unreadableEdits: boolean } | null;
  /** Results of running recognition again that are not in place. */
  readonly pendingRerun: boolean;
  /** Finished rows of this video in the batch. */
  readonly batchRows: number;
  /** Paths that stay, because the app did not write them. */
  readonly kept: readonly string[];
  /** Where the data folder leads when it is a link, or null. */
  readonly linkedTo: string | null;
  /** The deletion happens only while the backend would answer with the same one. */
  readonly token: string;
}

const strings = (v: unknown): string[] => (Array.isArray(v) ? v.filter((s): s is string => typeof s === "string") : []);
const text = (v: unknown): string | null => (typeof v === "string" ? v : null);
const count = (v: unknown): number => (typeof v === "number" && v > 0 ? Math.floor(v) : 0);

export async function fetchDeletion(b: Backend, projectId: string): Promise<DeletionFacts> {
  const o = asRecord(await call(b, `/api/projects/${projectId}/deletion`));
  if (typeof o?.["token"] !== "string") throw new ApiError(500, "unexpected deletion reply");
  const backup = asRecord(o["backup"]);
  return {
    videoPath: text(o["video_path"]),
    videoExists: o["video_exists"] === true,
    readable: o["readable"] === true,
    subtitleLangs: strings(o["subtitle_langs"]),
    transcript: o["transcript"] === true,
    editedLines: count(o["edited_lines"]),
    unreadableEdits: o["unreadable_edits"] === true,
    summaryLangs: strings(o["summary_langs"]),
    unfinishedLangs: strings(o["unfinished_langs"]),
    setAside: count(o["set_aside"]),
    backup: backup
      ? { madeAtMs: count(backup["made_at_ms"]), langs: strings(backup["langs"]), editedLines: count(backup["edited_lines"]), unreadableEdits: backup["unreadable_edits"] === true }
      : null,
    pendingRerun: o["pending_rerun"] === true,
    batchRows: count(o["batch_rows"]),
    kept: strings(o["kept"]),
    linkedTo: text(o["linked_to"]),
    token: o["token"],
  };
}

/** Deletes the video. Resolves with null, or with why some of its data waits for the next start. */
export async function deleteProject(b: Backend, projectId: string, token: string): Promise<Said | null> {
  const body = asRecord(await call(b, `/api/projects/${projectId}?seen=${encodeURIComponent(token)}`, { method: "DELETE" }));
  const unfinished = asRecord(body?.["unfinished"]);
  return unfinished ? saidField(unfinished, "error") : null;
}
