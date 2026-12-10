import { asRecord } from "../api/client";
import type { PluralTranslate, Translate } from "../i18n";

/**
 * A request that the model translate lines again, from the click to its end. `starting` waits for
 * the backend to take it, `waiting` for another job to finish, `running` reports each line once
 * it is settled. Once the job ends, `settling` reads the saved lines back, and edits stay blocked until
 * that worked (`failed` once it gave up). Then the state is idle again and a message says what happened.
 */
export type Retranslation =
  | { readonly kind: "idle" }
  | { readonly kind: "starting"; readonly ids: readonly number[] }
  | { readonly kind: "waiting" | "running"; readonly ids: readonly number[]; readonly jobId: string; readonly done: number; readonly cancelling: boolean }
  | { readonly kind: "settling"; readonly ids: readonly number[]; readonly failed: boolean };

export const IDLE: Retranslation = { kind: "idle" };

/** What the model did with one line: a new text, the text it had, nothing because every reply failed the checks, or nothing because the model stopped answering. */
export type LineResult = "changed" | "same" | "kept" | "not_done";

export interface LineOutcome {
  readonly id: number;
  readonly result: LineResult;
}

const RESULTS: readonly LineResult[] = ["changed", "same", "kept", "not_done"];

/** The lines of a `done` event. An entry that is not a line is left out. */
export function parseLines(data: unknown): LineOutcome[] {
  const lines = asRecord(data)?.["lines"];
  if (!Array.isArray(lines)) return [];
  return lines.flatMap((item): LineOutcome[] => {
    const o = asRecord(item);
    const result = RESULTS.find((r) => r === o?.["result"]);
    return typeof o?.["id"] === "number" && result ? [{ id: o["id"], result }] : [];
  });
}

/** Folds a `status` or `progress` event of the job into the run. */
export function reduceRetranslation(run: Retranslation, event: "status" | "progress", data: unknown): Retranslation {
  if (run.kind !== "waiting" && run.kind !== "running") return run;
  const o = asRecord(data);
  if (event === "status") return o?.["status"] === "running" ? { ...run, kind: "running" } : run;
  const done = typeof o?.["done"] === "number" ? o["done"] : run.done;
  return { ...run, kind: "running", done };
}

export const active = (run: Retranslation): boolean => run.kind !== "idle";

/** The ids the run asks for, none when idle. */
export const asked = (run: Retranslation): ReadonlySet<number> => new Set(run.kind === "idle" ? [] : run.ids);

/** The line above the cue list while the run is under way. */
export function progressText(run: Retranslation, t: Translate): string {
  if (run.kind === "idle" || run.kind === "starting") return t("retranslate.starting");
  if (run.kind === "waiting") return t("retranslate.waiting");
  if (run.kind === "settling") return t(run.failed ? "retranslate.lost" : "retranslate.settling");
  if (run.cancelling) return t("retranslate.cancelling");
  return t("retranslate.progress", { done: run.done, total: run.ids.length });
}

/** What the person is told once the run ended, counted by what became of each line. */
export function outcomeMessage(lines: readonly LineOutcome[], t: Translate, plural: PluralTranslate): string {
  const count = (result: LineResult) => lines.filter((l) => l.result === result).length;
  const changed = count("changed");
  const parts = [
    changed > 0 ? plural("retranslate.changed", changed) : "",
    count("same") > 0 ? plural("retranslate.same", count("same")) : "",
    count("kept") > 0 ? plural("retranslate.kept", count("kept")) : "",
    count("not_done") > 0 ? plural("retranslate.notDone", count("not_done")) : "",
  ].filter(Boolean);
  const said = parts.join(t("player.failedJoin"));
  return changed > 0 ? t("retranslate.doneUndo", { said }) : t("retranslate.done", { said });
}
