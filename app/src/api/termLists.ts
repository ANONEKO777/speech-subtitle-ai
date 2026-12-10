import { ApiError, type Backend, asRecord, call, callText } from "./client";

/** One term: the ways the talk says it (or the recogniser writes it), what each subtitle language wants, and a note for the model. */
export interface TermEntry {
  readonly said: readonly string[];
  readonly wanted: Readonly<Record<string, string>>;
  readonly note: string;
}

/** A named list. `langs` are its columns, in the order shown. */
export interface TermList {
  readonly id: string;
  readonly name: string;
  readonly langs: readonly string[];
  readonly entries: readonly TermEntry[];
}

/** What a translation uses: the lists that are on, and for a term two of them translate differently, the list the person picked (by term key). */
export interface TermChoice {
  readonly lists: readonly string[];
  readonly prefer: Readonly<Record<string, string>>;
}

export const NO_TERMS: TermChoice = { lists: [], prefer: {} };

export interface ConflictOption {
  readonly list: string;
  readonly text: string;
}

/** A term the lists that are on translate in more than one way. `chosen` is the list a run would use now. */
export interface TermConflict {
  readonly key: string;
  readonly term: string;
  readonly options: readonly ConflictOption[];
  readonly chosen: string;
}

/**
 * `applied`: the line has the fixed text. `undone`: it has the text from before again. `suggested`: a suggestion the
 * line does not have, never applied or undone. `changed`: the person changed the line since.
 */
export type FixState = "applied" | "undone" | "suggested" | "changed";

export interface TermFix {
  readonly id: number;
  readonly before: string;
  readonly after: string;
  /** The wanted forms the fix wrote into the line. */
  readonly terms: readonly string[];
  /** Only offered: the evidence was too weak to change the line by itself. */
  readonly suggested: boolean;
  readonly state: FixState;
}

export interface FixReport {
  readonly lang: string;
  readonly madeAtMs: number;
  /** Lines the model was asked about. */
  readonly looked: number;
  /** Lines whose replies all failed, which stay as they were. */
  readonly unchecked: number;
  /** Made by a translation with term lists on, not by the person asking. */
  readonly auto: boolean;
  readonly fixes: readonly TermFix[];
}

const unexpected = (what: string) => new ApiError(500, `unexpected ${what} reply`);

const strings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);

function parseEntry(raw: unknown): TermEntry {
  const o = asRecord(raw);
  const said = strings(o?.["said"]);
  if (said.length === 0) throw unexpected("term list");
  const wanted = Object.fromEntries(Object.entries(asRecord(o?.["wanted"]) ?? {}).filter((e): e is [string, string] => typeof e[1] === "string"));
  return { said, wanted, note: typeof o?.["note"] === "string" ? o["note"] : "" };
}

export function parseTermList(raw: unknown): TermList {
  const o = asRecord(raw);
  if (typeof o?.["id"] !== "string" || typeof o["name"] !== "string" || !Array.isArray(o["entries"])) throw unexpected("term list");
  return { id: o["id"], name: o["name"], langs: strings(o["langs"]), entries: o["entries"].map(parseEntry) };
}

export function parseTermLists(raw: unknown): TermList[] {
  const lists = asRecord(raw)?.["lists"];
  if (!Array.isArray(lists)) throw unexpected("term lists");
  return lists.map(parseTermList);
}

/** The choice of a reply. A project whose file is missing or damaged answers with none. */
export function parseChoice(raw: unknown): TermChoice {
  const o = asRecord(raw);
  const prefer = Object.fromEntries(Object.entries(asRecord(o?.["prefer"]) ?? {}).filter((e): e is [string, string] => typeof e[1] === "string"));
  return { lists: [...new Set(strings(o?.["lists"]))], prefer };
}

export function parseConflicts(raw: unknown): TermConflict[] {
  const list = asRecord(raw)?.["conflicts"];
  if (!Array.isArray(list)) throw unexpected("term conflicts");
  return list.flatMap((item): TermConflict[] => {
    const o = asRecord(item);
    if (typeof o?.["key"] !== "string" || typeof o["term"] !== "string" || typeof o["chosen"] !== "string" || !Array.isArray(o["options"])) return [];
    const options = o["options"].flatMap((opt): ConflictOption[] => {
      const p = asRecord(opt);
      return typeof p?.["list"] === "string" && typeof p["text"] === "string" ? [{ list: p["list"], text: p["text"] }] : [];
    });
    return [{ key: o["key"], term: o["term"], options, chosen: o["chosen"] }];
  });
}

const FIX_STATES: readonly FixState[] = ["applied", "undone", "suggested", "changed"];

/** A reply with no report is `null`, which is how the backend says there is nothing to review. */
export function parseReport(raw: unknown): FixReport | null {
  const body = asRecord(raw);
  if (!body || !("report" in body)) throw unexpected("term fix");
  const o = asRecord(body["report"]);
  if (o === null) return null;
  if (typeof o["lang"] !== "string" || typeof o["looked"] !== "number" || typeof o["unchecked"] !== "number" || !Array.isArray(o["fixes"])) throw unexpected("term fix");
  const fixes = o["fixes"].flatMap((item): TermFix[] => {
    const f = asRecord(item);
    const state = FIX_STATES.find((s) => s === f?.["state"]);
    if (typeof f?.["id"] !== "number" || typeof f["before"] !== "string" || typeof f["after"] !== "string" || !state) return [];
    return [{ id: f["id"], before: f["before"], after: f["after"], terms: strings(f["terms"]), suggested: f["suggested"] === true, state }];
  });
  return { lang: o["lang"], madeAtMs: typeof o["made_at_ms"] === "number" ? o["made_at_ms"] : 0, looked: o["looked"], unchecked: o["unchecked"], auto: o["auto"] === true, fixes };
}

/** What a list is saved as. A language with no translation is left out of `wanted`, which leaves the term to the model there. */
export interface TermListBody {
  readonly name: string;
  readonly langs: readonly string[];
  readonly entries: readonly TermEntry[];
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export async function fetchTermLists(b: Backend): Promise<TermList[]> {
  return parseTermLists(await call(b, "/api/term-lists"));
}

export async function createTermList(b: Backend, body: TermListBody): Promise<TermList> {
  return parseTermList(await call(b, "/api/term-lists", json(body)));
}

export async function saveTermList(b: Backend, id: string, body: TermListBody): Promise<TermList> {
  return parseTermList(await call(b, `/api/term-lists/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(body) }));
}

export async function deleteTermList(b: Backend, id: string): Promise<void> {
  await call(b, `/api/term-lists/${encodeURIComponent(id)}`, { method: "DELETE" });
}

/** A list from the text of a CSV or an exported JSON file. `name` names it when the file does not. */
export async function importTermList(b: Backend, text: string, name: string): Promise<TermList> {
  return parseTermList(await call(b, "/api/term-lists/import", json({ text, name })));
}

export type ExportFormat = "csv" | "json";

export function exportTermList(b: Backend, id: string, format: ExportFormat): Promise<string> {
  return callText(b, `/api/term-lists/${encodeURIComponent(id)}/export?format=${format}`);
}

/** The request body for `options.term_lists` of a job or a queued video. */
export const termBody = (choice: TermChoice) => ({ lists: [...choice.lists], prefer: { ...choice.prefer } });

export async function fetchConflicts(b: Backend, choice: TermChoice, targetLang: string): Promise<TermConflict[]> {
  return parseConflicts(await call(b, "/api/term-lists/conflicts", json({ term_lists: termBody(choice), target_lang: targetLang })));
}

export async function fetchProjectChoice(b: Backend, projectId: string): Promise<TermChoice> {
  return parseChoice(await call(b, `/api/projects/${projectId}/term-lists`));
}

export async function putProjectChoice(b: Backend, projectId: string, choice: TermChoice): Promise<TermChoice> {
  return parseChoice(await call(b, `/api/projects/${projectId}/term-lists`, { method: "PUT", body: JSON.stringify(termBody(choice)) }));
}

const fixPath = (projectId: string, lang: string, tail = "") => `/api/projects/${projectId}/term-fix${tail}?target_lang=${encodeURIComponent(lang)}`;

/** Starts correcting the finished `lang` translation with the lists the project has on. Returns the job to follow. */
export async function startTermFix(b: Backend, projectId: string, lang: string): Promise<string> {
  const job = asRecord(await call(b, `/api/projects/${projectId}/term-fix`, json({ target_lang: lang })));
  if (typeof job?.["id"] !== "string") throw unexpected("job");
  return job["id"];
}

export async function fetchFixReport(b: Backend, projectId: string, lang: string): Promise<FixReport | null> {
  return parseReport(await call(b, fixPath(projectId, lang)));
}

export async function undoFixes(b: Backend, projectId: string, lang: string, ids: readonly number[]): Promise<FixReport | null> {
  return parseReport(await call(b, fixPath(projectId, lang, "/undo"), json({ ids })));
}

export async function redoFixes(b: Backend, projectId: string, lang: string, ids: readonly number[]): Promise<FixReport | null> {
  return parseReport(await call(b, fixPath(projectId, lang, "/redo"), json({ ids })));
}

/** Closes the review. The fixes stay in the subtitles as hand edits. */
export async function dismissFixReport(b: Backend, projectId: string, lang: string): Promise<void> {
  await call(b, fixPath(projectId, lang), { method: "DELETE" });
}
