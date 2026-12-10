import { type Backend, asRecord, call } from "../api/client";
import { type Said, saidField } from "../i18n/said";
import { CHINESE, type SourceLang } from "../api/sourceLang";
import { type TermChoice, termBody } from "../api/termLists";
import type { BatchSettings, Snapshot } from "./model";
import { parseSettings, parseSnapshot } from "./model";

export const fetchQueue = async (b: Backend): Promise<Snapshot> => parseSnapshot(await call(b, "/api/queue"));

export interface AddEntry {
  readonly path: string;
  /** The languages to translate into, one queue item each, in this order. */
  readonly langs: readonly string[];
  /** The language spoken in the video. */
  readonly source: SourceLang;
  /** A folder is scanned by the backend for videos. */
  readonly folder?: { readonly recursive: boolean };
}

export interface Skipped {
  readonly path: string;
  readonly reason: Said;
}

/** `keepScript` is for the Chinese videos of the request. `terms` are the term lists every video of the request uses; without them each keeps the lists its project had. Each video joins `playlist`, if given, once it has its subtitles. */
export async function addToQueue(
  b: Backend,
  entries: readonly AddEntry[],
  keepScript = false,
  terms: TermChoice | null = null,
  playlist: string | null = null,
): Promise<{ added: number; skipped: Skipped[] }> {
  const targets = (e: AddEntry) => (e.langs.length === 1 ? { target_lang: e.langs[0] } : { target_langs: e.langs });
  const items = entries.filter((e) => !e.folder).map((e) => ({ path: e.path, ...targets(e), source_lang: e.source }));
  const folders = entries.flatMap((e) =>
    e.folder ? [{ path: e.path, ...targets(e), source_lang: e.source, recursive: e.folder.recursive }] : [],
  );
  const keep = keepScript && entries.some((e) => e.source === CHINESE) ? { keep_script: true } : {};
  const listed = terms === null ? {} : { term_lists: termBody(terms) };
  const options = Object.keys(keep).length + Object.keys(listed).length > 0 ? { options: { ...keep, ...listed } } : {};
  const body = asRecord(await call(b, "/api/queue/items", { method: "POST", body: JSON.stringify({ items, folders, ...options, ...(playlist === null ? {} : { playlist }) }) }));
  const skipped = (Array.isArray(body?.["skipped"]) ? (body["skipped"] as unknown[]) : []).flatMap((s): Skipped[] => {
    const o = asRecord(s);
    return typeof o?.["path"] === "string" ? [{ path: o["path"], reason: saidField(o, "reason") }] : [];
  });
  return { added: Array.isArray(body?.["added"]) ? body["added"].length : 0, skipped };
}

export type ItemAction = "pause" | "resume" | "cancel" | "retry";

export const itemAction = (b: Backend, id: string, action: ItemAction) =>
  call(b, `/api/queue/items/${encodeURIComponent(id)}/${action}`, { method: "POST" });

export const removeItem = (b: Backend, id: string) =>
  call(b, `/api/queue/items/${encodeURIComponent(id)}`, { method: "DELETE" });

/** Removes the finished items. Returns how many stayed because their video still has to join its playlist. */
export async function removeFinished(b: Backend): Promise<number> {
  const kept = asRecord(await call(b, "/api/queue/finished", { method: "DELETE" }))?.["kept"];
  return Array.isArray(kept) ? kept.length : 0;
}

export const reorderQueue = (b: Backend, ids: readonly string[]) =>
  call(b, "/api/queue/order", { method: "PUT", body: JSON.stringify({ ids }) });

export const setQueuePaused = (b: Backend, paused: boolean, interrupt = false) =>
  call(b, `/api/queue/${paused ? "pause" : "resume"}`, {
    method: "POST",
    ...(paused ? { body: JSON.stringify({ interrupt }) } : {}),
  });

export async function putSettings(b: Backend, s: BatchSettings): Promise<BatchSettings> {
  const body = await call(b, "/api/queue/settings", {
    method: "PUT",
    body: JSON.stringify({ on_done: s.onDone, allow_power: s.allowPower }),
  });
  return parseSettings(asRecord(body)?.["settings"]);
}

export const cancelPower = (b: Backend) => call(b, "/api/queue/power/cancel", { method: "POST" });
