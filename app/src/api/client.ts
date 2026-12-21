import { type Translate, tZhTW } from "../i18n";
import { type Backup, type PendingRerun, parseBackup, parsePending } from "./rerun";
import type { Cue, ScreenText } from "../player/cues";
import { DEFAULT_SOURCE, ENGLISH_SOURCE, type ProjectSource, type Unavailable, parseSourceCode, parseUnavailable } from "./sourceLang";
import { type DefaultTargets, type SourceTargets, parseDefaultTargets, parseSourceTargets } from "./targets";
import { type Notice, parseNotices } from "../i18n/said";
import { type TermChoice, termBody } from "./termLists";

export interface Backend {
  readonly port: number;
  readonly token: string;
}

export interface ProjectView {
  readonly id: string;
  readonly videoPath: string;
  readonly translated: boolean;
  readonly activeJob: string | null;
  /** What `activeJob` does. A rerun of recognition and a correction with term lists are followed in the player, the others on their own screen. */
  readonly activeJobKind: JobKind | null;
  /** The languages `activeJob` takes, which the project records only once the job has started. */
  readonly activeJobLangs?: { readonly source: string; readonly target: string } | null;
  /** An earlier speech recognition made the words, and the person has not dismissed saying so. */
  readonly olderRecognition: boolean;
  readonly previous: Backup | null;
  readonly pendingRerun: PendingRerun | null;
  readonly activeLang: string;
  /** The languages whose subtitles are finished and whose summary failed. */
  readonly summaryFailed: readonly string[];
  /** Codes of the languages whose translation is finished, the active one first. */
  readonly translatedLangs: readonly string[];
  /** How the speech of the video was taken. */
  readonly source: ProjectSource;
  /** The cues of each language's translation that the translator could not do, for the languages that have any. */
  readonly failedCues: Readonly<Record<string, CueFailures>>;
}

export type JobKind = "run" | "summary" | "rerecognize" | "retranslate" | "term_fix" | "redo_range";

const JOB_KINDS: readonly JobKind[] = ["run", "summary", "rerecognize", "retranslate", "term_fix", "redo_range"];

const jobKind = (value: unknown): JobKind | null => JOB_KINDS.find((kind) => kind === value) ?? null;

const jobLangs = (source: unknown, target: unknown) => (typeof source === "string" && typeof target === "string" ? { source, target } : null);

/** The backend sends the revisions; the notice is due while words are older and not dismissed since. */
function noticeDue(value: unknown): boolean {
  const o = asRecord(value);
  return o?.["older"] === true && typeof o["current"] === "number" && typeof o["dismissed"] === "number" && o["dismissed"] < o["current"];
}

/** Cue ids of one translation that failed every attempt. `english` are the failed cues that show their English. */
export interface CueFailures {
  readonly failed: readonly number[];
  readonly english: readonly number[];
}

/** A cue the backend refused to save, with the reason. */
export interface CueProblem {
  readonly id: number;
  readonly code: string;
  readonly message: string;
  readonly other: number | null;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly problems: readonly CueProblem[] = [],
    /** The `detail` of the error body, for callers that read more than the message. */
    readonly detail: unknown = null,
    /** The notices inside `message`, so the window can word it (`i18n/notice.ts`). */
    readonly notices: readonly Notice[] = [],
  ) {
    super(message);
  }
}

export const base = (b: Backend) => `http://127.0.0.1:${b.port}`;

export function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

export async function call(b: Backend, path: string, init: RequestInit = {}): Promise<unknown> {
  const res = await fetch(base(b) + path, {
    ...init,
    headers: {
      authorization: `Bearer ${b.token}`,
      ...(init.body === undefined ? {} : { "content-type": "application/json" }),
    },
  });
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw apiError(res.status, res.statusText, body);
  return body;
}

function apiError(status: number, statusText: string, body: unknown): ApiError {
  const detail = asRecord(body)?.["detail"];
  const notices = parseNotices(asRecord(body)?.["notices"]);
  if (typeof detail === "string") return new ApiError(status, detail, [], detail, notices);
  const o = asRecord(detail);
  const list = Array.isArray(o?.["problems"]) ? (o["problems"] as unknown[]) : [];
  const problems = list.flatMap((item): CueProblem[] => {
    const p = asRecord(item);
    if (typeof p?.["id"] !== "number" || typeof p["code"] !== "string") return [];
    const other = p["other"];
    return [{ id: p["id"], code: p["code"], message: String(p["message"] ?? ""), other: typeof other === "number" ? other : null }];
  });
  return new ApiError(status, typeof o?.["message"] === "string" ? o["message"] : statusText, problems, detail, notices);
}

export async function callText(b: Backend, path: string): Promise<string> {
  const res = await fetch(base(b) + path, { headers: { authorization: `Bearer ${b.token}` } });
  if (!res.ok) throw apiError(res.status, res.statusText, await res.json().catch(() => null));
  return res.text();
}

/**
 * The summary of a language whose subtitles are finished was tried and failed. A summary the person cancelled is
 * not a failure.
 */
function summaryFailedIn(steps: unknown): boolean {
  const s = asRecord(steps);
  const done = (step: string) => asRecord(s?.[step])?.["status"] === "done";
  const summary = asRecord(s?.["summarize"]);
  return done("translate") && done("export") && summary?.["status"] === "failed" && summary["error"] !== "cancelled";
}

function projectView(body: unknown): ProjectView {
  const o = asRecord(body);
  const translate = asRecord(asRecord(o?.["steps"])?.["translate"]);
  if (typeof o?.["id"] !== "string" || typeof o["video_path"] !== "string") {
    throw new ApiError(500, "unexpected project reply");
  }
  const job = o["active_job"];
  const active = typeof o["active_lang"] === "string" ? o["active_lang"] : "zh-TW";
  const languages = asRecord(o["languages"]) ?? {};
  const translatedLangs = Object.entries(languages)
    .filter(([, steps]) => asRecord(asRecord(steps)?.["translate"])?.["status"] === "done")
    .map(([code]) => code)
    .sort((a, b) => Number(b === active) - Number(a === active));
  return {
    id: o["id"],
    videoPath: o["video_path"],
    translated: translate?.["status"] === "done",
    activeJob: typeof job === "string" ? job : null,
    activeJobKind: jobKind(o["active_job_kind"]),
    activeJobLangs: jobLangs(o["active_job_source"], o["active_job_target"]),
    olderRecognition: noticeDue(o["recognition"]),
    previous: parseBackup(o["previous"]),
    pendingRerun: parsePending(o["rerun"]),
    activeLang: active,
    translatedLangs,
    summaryFailed: Object.entries(languages).flatMap(([code, steps]) => (summaryFailedIn(steps) ? [code] : [])),
    source: { lang: parseSourceCode(o["source_lang"]), keepScript: o["keep_script"] === true },
    failedCues: parseFailedCues(o["failed_cues"]),
  };
}

const ids = (value: unknown): number[] => (Array.isArray(value) ? value.filter((v): v is number => typeof v === "number") : []);

export function parseFailedCues(raw: unknown): Record<string, CueFailures> {
  const out: Record<string, CueFailures> = {};
  for (const [code, value] of Object.entries(asRecord(raw) ?? {})) {
    const o = asRecord(value);
    const failed = ids(o?.["failed"]);
    const english = ids(o?.["english"]);
    if (failed.length > 0 || english.length > 0) out[code] = { failed, english };
  }
  return out;
}

export async function fetchProject(b: Backend, projectId: string): Promise<ProjectView> {
  return projectView(await call(b, `/api/projects/${projectId}`));
}

export interface LanguageInfo {
  readonly code: string;
  readonly name: string;
  readonly nativeName: string;
  /** Translation quality the backend vouches for; `experimental` is shown with a label. */
  readonly quality: "stable" | "experimental";
}

export interface LanguageSet {
  readonly defaultCode: string;
  readonly languages: LanguageInfo[];
  /** The video languages this machine cannot process now, with the reason. */
  readonly unavailable: Unavailable;
  /** What each video language can be translated into, as the backend lists it. */
  readonly targets: SourceTargets;
  /** The subtitle language the backend gives each video language when none is wanted. */
  readonly defaultTargets?: DefaultTargets;
}

export async function fetchLanguageSet(b: Backend, t: Translate = tZhTW): Promise<LanguageSet> {
  const body = asRecord(await call(b, "/api/languages"));
  const list = body?.["languages"];
  if (!Array.isArray(list)) throw new ApiError(500, "unexpected languages reply");
  const languages = list.flatMap((item): LanguageInfo[] => {
    const l = asRecord(item);
    if (typeof l?.["code"] !== "string" || typeof l["name"] !== "string" || typeof l["native_name"] !== "string") return [];
    const quality = l["quality"] === "experimental" ? "experimental" : "stable";
    return [{ code: l["code"], name: l["name"], nativeName: l["native_name"], quality }];
  });
  return {
    defaultCode: typeof body?.["default"] === "string" ? body["default"] : "zh-TW",
    languages,
    unavailable: parseUnavailable(body?.["sources"], t),
    targets: parseSourceTargets(body?.["sources"]),
    defaultTargets: parseDefaultTargets(body?.["sources"]),
  };
}

export async function fetchLanguages(b: Backend): Promise<LanguageInfo[]> {
  return (await fetchLanguageSet(b)).languages;
}

export async function createProject(b: Backend, videoPath: string): Promise<ProjectView> {
  const body = JSON.stringify({ video_path: videoPath });
  return projectView(await call(b, "/api/projects", { method: "POST", body }));
}

/**
 * Starts the pipeline. `targetLang` is left out for the default language, as the first release asked. `terms` are the
 * term lists to use, which the project then remembers. Without them it keeps the lists it had. The backend
 * refuses a second job on a project with "job <id> is already running", which a person should not have to read.
 */
export async function startJob(
  b: Backend,
  projectId: string,
  source: ProjectSource = ENGLISH_SOURCE,
  targetLang: string | null = null,
  t: Translate = tZhTW,
  terms: TermChoice | null = null,
): Promise<string> {
  const request = {
    source_lang: source.lang,
    ...(source.keepScript ? { keep_script: true } : {}),
    ...(targetLang === null ? {} : { target_lang: targetLang }),
    ...(terms === null ? {} : { term_lists: termBody(terms) }),
  };
  return submitJob(b, projectId, request, t);
}

/** Makes only the summary of `targetLang`, over the subtitles the project has. */
export function startSummary(b: Backend, projectId: string, targetLang: string, t: Translate = tZhTW): Promise<string> {
  return submitJob(b, projectId, { summary_only: true, target_lang: targetLang }, t);
}

async function submitJob(b: Backend, projectId: string, request: object, t: Translate, route = "jobs"): Promise<string> {
  const body = asRecord(
    await call(b, `/api/projects/${projectId}/${route}`, { method: "POST", body: JSON.stringify(request) }).catch((e: unknown) => {
      if (e instanceof ApiError && e.status === 409 && e.notices.length === 0) throw new ApiError(409, t("errors.jobRunning"));
      throw e;
    }),
  );
  if (typeof body?.["id"] !== "string") throw new ApiError(500, "unexpected job reply");
  return body["id"];
}

/** Asks the model to translate the lines `ids` of `lang` again. The job waits behind any other, and saves the new texts as a person's correction. */
export function startRetranslate(b: Backend, projectId: string, lang: string, ids: readonly number[], t: Translate = tZhTW): Promise<string> {
  return submitJob(b, projectId, { target_lang: lang, ids }, t, "retranslate");
}

export async function cancelJob(b: Backend, jobId: string): Promise<void> {
  await call(b, `/api/jobs/${jobId}/cancel`, { method: "POST" });
}

/** Whether the job has ended, whatever way. A job the backend no longer knows has not ended as far as this tells, so the call throws. */
export async function jobEnded(b: Backend, jobId: string): Promise<boolean> {
  const status = asRecord(await call(b, `/api/jobs/${jobId}`))?.["status"];
  return status === "done" || status === "failed" || status === "cancelled";
}

const targetQuery = (lang: string) => `target_lang=${encodeURIComponent(lang)}`;

/**
 * A cue of a Japanese project has `src` and `lang`. A cue of an English project keeps the first
 * release's layout, with the source text under `en` and no `lang`. The `en` that the backend adds
 * to a Japanese cue as a temporary alias is never read.
 */
function parseCues(body: unknown): Cue[] {
  const list = asRecord(body)?.["cues"];
  if (!Array.isArray(list)) throw new ApiError(500, "unexpected subtitles reply");
  return list.map((item): Cue => {
    const c = asRecord(item);
    const named = typeof c?.["src"] === "string";
    const text = named ? c["src"] : c?.["en"];
    if (
      typeof c?.["id"] !== "number" ||
      typeof c["start_ms"] !== "number" ||
      typeof c["end_ms"] !== "number" ||
      typeof text !== "string" ||
      typeof c["zh"] !== "string" ||
      (named && typeof c["lang"] !== "string")
    ) {
      throw new ApiError(500, "unexpected cue");
    }
    const lang = named ? String(c["lang"]) : DEFAULT_SOURCE;
    const cue = { id: c["id"], startMs: c["start_ms"], endMs: c["end_ms"], src: text, lang, zh: c["zh"] };
    return c["screens"] === undefined ? cue : { ...cue, screens: parseScreens(c["screens"]) };
  });
}

function parseScreens(list: unknown): ScreenText[] {
  if (!Array.isArray(list)) throw new ApiError(500, "unexpected cue");
  return list.map((item): ScreenText => {
    const s = asRecord(item);
    if (typeof s?.["start_ms"] !== "number" || typeof s["end_ms"] !== "number" || typeof s["zh"] !== "string") {
      throw new ApiError(500, "unexpected cue");
    }
    return { startMs: s["start_ms"], endMs: s["end_ms"], zh: s["zh"] };
  });
}

export async function fetchCues(b: Backend, projectId: string, lang: string): Promise<Cue[]> {
  return parseCues(await call(b, `/api/projects/${projectId}/subtitles?lang=bilingual&format=json&${targetQuery(lang)}`));
}

/** Saves the whole cue list of `lang`. The backend refuses it with `problems` naming the bad cues. Its request body still calls the source text `en`. */
export async function putCues(b: Backend, projectId: string, lang: string, cues: readonly Cue[]): Promise<void> {
  const body = JSON.stringify({
    cues: cues.map((c) => ({ id: c.id, start_ms: c.startMs, end_ms: c.endMs, en: c.src, zh: c.zh })),
  });
  await call(b, `/api/projects/${projectId}/subtitles?${targetQuery(lang)}`, { method: "PUT", body });
}

/** Ids of the cues a person corrected, which a rerun of translate keeps. */
export async function fetchEditedIds(b: Backend, projectId: string, lang: string): Promise<number[]> {
  const ids = asRecord(await call(b, `/api/projects/${projectId}/edits?${targetQuery(lang)}`))?.["ids"];
  return Array.isArray(ids) ? ids.filter((id): id is number => typeof id === "number") : [];
}

/** The summary of `lang`, or null while that language has none. */
export async function fetchSummary(b: Backend, projectId: string, lang: string): Promise<string | null> {
  try {
    return await callText(b, `/api/projects/${projectId}/summary?lang=${encodeURIComponent(lang)}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) return null;
    throw e;
  }
}

export interface SummaryState {
  /** The summary was written from a fallback (a degraded summarize step), which the reader should not trust as normal. */
  readonly degraded: boolean;
  /** Making it failed, over subtitles that are finished. */
  readonly failed: boolean;
}

export async function fetchSummaryState(b: Backend, projectId: string, lang: string): Promise<SummaryState> {
  const steps = asRecord(asRecord(asRecord(await call(b, `/api/projects/${projectId}`))?.["languages"])?.[lang]);
  return { degraded: asRecord(steps?.["summarize"])?.["degraded"] === true, failed: summaryFailedIn(steps) };
}

export interface SubtitleRequest {
  readonly show: "en" | "zh" | "bilingual";
  readonly format: "srt" | "vtt" | "ass";
}

export function fetchSubtitleText(b: Backend, projectId: string, lang: string, r: SubtitleRequest): Promise<string> {
  return callText(b, `/api/projects/${projectId}/subtitles?lang=${r.show}&format=${r.format}&${targetQuery(lang)}`);
}

export function eventsUrl(b: Backend, jobId: string): string {
  return `${base(b)}/api/jobs/${jobId}/events?token=${encodeURIComponent(b.token)}`;
}
