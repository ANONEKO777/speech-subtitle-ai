import { type Translate, tZhTW } from "../i18n";
import { STEPS, type Step } from "../progress/job";
import { ApiError, type Backend, asRecord, call } from "./client";
import { type ProjectSource, parseSourceCode } from "./sourceLang";

/** The subtitles that a rerun or a put back replaced, which the backend keeps. */
export interface Backup {
  /** When they were last worked on. It also names this backup in a put back. */
  readonly madeAtMs: number;
  readonly langs: readonly string[];
  readonly source: ProjectSource;
}

/** A rerun that did not end in new subtitles. `ready` made them all and could not swap them in. */
export interface PendingRerun {
  readonly state: "stopped" | "ready";
  /** The first step a stopped rerun did not finish, or null. */
  readonly step: Step | null;
  /** The settings it ran with, which continue it. */
  readonly source: ProjectSource;
}

/** What a rerun with some settings would make, as the backend plans it. */
export interface RerunPlan {
  readonly targets: readonly string[];
  /** Translated now, and not possible from the chosen speech: they stay in the backup only. */
  readonly dropped: readonly string[];
  /** Made although the project lacks it, because none of its languages is possible. */
  readonly added: readonly string[];
}

const codes = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);

const sourceOf = (o: Record<string, unknown>): ProjectSource => ({ lang: parseSourceCode(o["source_lang"]), keepScript: o["keep_script"] === true });

export function parseBackup(value: unknown): Backup | null {
  const o = asRecord(value);
  if (typeof o?.["made_at_ms"] !== "number") return null;
  return { madeAtMs: o["made_at_ms"], langs: codes(o["langs"]), source: sourceOf(o) };
}

export function parsePending(value: unknown): PendingRerun | null {
  const o = asRecord(value);
  const state = o?.["state"];
  if (!o || (state !== "stopped" && state !== "ready")) return null;
  return { state, step: STEPS.find((s) => s === o["step"]) ?? null, source: sourceOf(o) };
}

/** The backend says that a job holds the video by the job's id, which a person should not have to read. */
const busyInWords = (t: Translate) => (e: unknown): never => {
  const held = e instanceof ApiError && e.status === 409 && (e.notices.length === 0 || e.notices.some((n) => n.code === "cues.jobUsing"));
  if (held) throw new ApiError(409, t("errors.jobRunning"));
  throw e;
};

export async function fetchRerunPlan(b: Backend, projectId: string, choice: ProjectSource, t: Translate = tZhTW): Promise<RerunPlan> {
  const query = new URLSearchParams({ source_lang: choice.lang, keep_script: String(choice.keepScript) });
  const o = asRecord(await call(b, `/api/projects/${projectId}/rerecognize?${query}`).catch(busyInWords(t)));
  if (!Array.isArray(o?.["targets"])) throw new ApiError(500, "unexpected rerun plan reply");
  return { targets: codes(o["targets"]), dropped: codes(o["dropped"]), added: codes(o["added"]) };
}

/** Starts running recognition again and returns the job id. */
export async function startRerun(b: Backend, projectId: string, choice: ProjectSource, t: Translate = tZhTW): Promise<string> {
  const body = JSON.stringify({ source_lang: choice.lang, keep_script: choice.keepScript });
  const o = asRecord(await call(b, `/api/projects/${projectId}/rerecognize`, { method: "POST", body }).catch(busyInWords(t)));
  if (typeof o?.["id"] !== "string") throw new ApiError(500, "unexpected job reply");
  return o["id"];
}

/** Swaps the backup named by `madeAtMs` back in. A second request for the same one is refused. */
export async function putBack(b: Backend, projectId: string, madeAtMs: number, t: Translate = tZhTW): Promise<void> {
  const body = JSON.stringify({ made_at_ms: madeAtMs });
  await call(b, `/api/projects/${projectId}/previous/restore`, { method: "POST", body }).catch(busyInWords(t));
}
