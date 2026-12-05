import type { NamedLanguage } from "../i18n/languageName";
import type { LanguageInfo } from "./client";

/** A language a video in some source language can be translated into. */
export interface Target {
  readonly code: string;
  readonly name: string;
  readonly nativeName: string;
  /** The backend says this pair is not yet judged: a Japanese talk into Korean, for one. */
  readonly experimental: boolean;
}

/** `sources[].targets` of `GET /api/languages`, by source language, in the order the backend lists them. */
export type SourceTargets = Readonly<Partial<Record<string, readonly Target[]>>>;

const asObject = (v: unknown): Record<string, unknown> | null =>
  typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : null;

export function parseSourceTargets(sources: unknown): SourceTargets {
  if (!Array.isArray(sources)) return {};
  const out: Record<string, readonly Target[]> = {};
  for (const item of sources as unknown[]) {
    const s = asObject(item);
    if (typeof s?.["code"] !== "string" || !Array.isArray(s["targets"])) continue;
    out[s["code"]] = (s["targets"] as unknown[]).flatMap((t): Target[] => {
      const o = asObject(t);
      if (typeof o?.["code"] !== "string" || typeof o["name"] !== "string" || typeof o["native_name"] !== "string") return [];
      return [{ code: o["code"], name: o["name"], nativeName: o["native_name"], experimental: o["experimental"] === true }];
    });
  }
  return out;
}

/** `sources[].default_target` of `GET /api/languages`, by source language. */
export type DefaultTargets = Readonly<Partial<Record<string, string>>>;

export function parseDefaultTargets(sources: unknown): DefaultTargets {
  if (!Array.isArray(sources)) return {};
  const out: Record<string, string> = {};
  for (const item of sources as unknown[]) {
    const s = asObject(item);
    if (typeof s?.["code"] === "string" && typeof s["default_target"] === "string") out[s["code"]] = s["default_target"];
  }
  return out;
}

interface TargetSource {
  readonly languages: readonly LanguageInfo[];
  readonly targets: SourceTargets;
  readonly defaultTargets?: DefaultTargets;
}

/**
 * The languages a video in `source` can be translated into. The backend's own list decides. A
 * backend that gives none for a source (an older one) offers every language but the source's own.
 */
export function targetsOf(set: TargetSource, source: string): readonly Target[] {
  const listed = set.targets[source];
  if (listed !== undefined) return listed;
  return set.languages
    .filter((l) => l.code !== source)
    .map((l) => ({ code: l.code, name: l.name, nativeName: l.nativeName, experimental: l.quality === "experimental" }));
}

/** `wanted` when `source` can be translated into it, else the source's default, else the first language it can. */
export function targetFor(set: TargetSource, source: string, wanted: string): string {
  const all = targetsOf(set, source);
  const listed = (code: string | undefined) => all.find((t) => t.code === code)?.code;
  return listed(wanted) ?? listed(set.defaultTargets?.[source]) ?? all[0]?.code ?? wanted;
}

/** `wanted` without the languages `source` cannot use, in the order the backend lists them. At least one stays. */
export function targetsFor(set: TargetSource, source: string, wanted: readonly string[]): readonly string[] {
  const kept = targetsOf(set, source).filter((t) => wanted.includes(t.code)).map((t) => t.code);
  return kept.length > 0 ? kept : [targetFor(set, source, wanted[0] ?? "")];
}

/** The backend's record of a target language, or its bare code when the backend does not list it. */
export const targetLanguage = (set: TargetSource, source: string, code: string): NamedLanguage =>
  targetsOf(set, source).find((t) => t.code === code) ?? set.languages.find((l) => l.code === code) ?? { code };

export const isExperimentalTarget = (set: TargetSource, source: string, code: string): boolean =>
  targetsOf(set, source).find((t) => t.code === code)?.experimental ?? false;
