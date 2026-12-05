import { type PlainKey, type Translate, tZhTW } from "../i18n";

/** The language spoken in a video that the window offers. Matches the backend's source table (`backend/core/source_langs.py`). `ja+en` is a talk that changes between Japanese and English, `zh` is Mandarin. */
export type SourceLang = "en" | "ja" | "ja+en" | "zh";

export const DEFAULT_SOURCE: SourceLang = "en";
export const MIXED: SourceLang = "ja+en";
export const CHINESE: SourceLang = "zh";

/** How a project's speech was taken, as the backend stores it. `lang` may be a code this window cannot offer: it is shown as is and sent back unchanged. */
export interface ProjectSource {
  readonly lang: string;
  /** Chinese only: the characters stay as speech recognition wrote them, not converted to Traditional. */
  readonly keepScript: boolean;
}

export const ENGLISH_SOURCE: ProjectSource = { lang: DEFAULT_SOURCE, keepScript: false };

/** The speech a person picked. The character switch means something for Chinese only. */
export const pickedSource = (lang: SourceLang, keepScript: boolean): ProjectSource => ({ lang, keepScript: keepScript && lang === CHINESE });

/** The `lang` attribute of text in a speaker's own words. Chinese converted to Traditional characters says so, so a window in any language draws it with a Traditional font. */
export const sourceHtmlLang = (lang: string, keepScript: boolean): string => (lang === CHINESE && !keepScript ? "zh-Hant" : lang);

export const SOURCE_LANGS: ReadonlyArray<{ readonly code: SourceLang; readonly label: PlainKey; readonly tag: PlainKey }> = [
  { code: "en", label: "source.label.en", tag: "source.tag.en" },
  { code: "ja", label: "source.label.ja", tag: "source.tag.ja" },
  { code: "ja+en", label: "source.label.mixed", tag: "source.tag.mixed" },
  { code: "zh", label: "source.label.zh", tag: "source.tag.zh" },
];

const NOTE_KEYS: Readonly<Partial<Record<SourceLang, PlainKey>>> = { ja: "source.note.ja", "ja+en": "source.note.mixed", zh: "source.note.zh" };

/** What a person is told after picking a language whose subtitles come out in a few languages only. */
export const sourceNote = (code: SourceLang, t: Translate): string | undefined => {
  const key = NOTE_KEYS[code];
  return key === undefined ? undefined : t(key);
};

/** The picker's language for a code, or null for one this window cannot offer. */
export const offered = (code: unknown): SourceLang | null => SOURCE_LANGS.find((l) => l.code === code)?.code ?? null;

/** The value of a `<select>` of video languages. Never use it on a code a project holds: `parseSourceCode` keeps that. */
export const parseSourceLang = (value: unknown): SourceLang => offered(value) ?? DEFAULT_SOURCE;

/** The code a project or a batch item names. An absent one is English, the only source older projects had. */
export const parseSourceCode = (value: unknown): string => (typeof value === "string" && value !== "" ? value : DEFAULT_SOURCE);

export const sourceLabel = (code: string, t: Translate = tZhTW): string => {
  const found = SOURCE_LANGS.find((l) => l.code === code);
  return found ? t(found.label) : code;
};

/** The small tag that says which language a video is in, such as 日文影片 or 日英混合. */
export const sourceTag = (code: string, t: Translate = tZhTW): string => {
  const found = SOURCE_LANGS.find((l) => l.code === code);
  return found ? t(found.tag) : t("source.tag.unknown", { code });
};

/** Why this machine cannot process a source language, by the code the backend gives. */
const UNAVAILABLE_KEYS: Readonly<Record<string, PlainKey>> = {
  missing_files: "source.unavailable.missingFiles",
  cpu: "source.unavailable.cpu",
};

/** The source languages this machine cannot process, each with the reason in words. A language that is not listed can be picked. */
export type Unavailable = Readonly<Partial<Record<SourceLang, string>>>;

export function parseUnavailable(sources: unknown, t: Translate = tZhTW): Unavailable {
  if (!Array.isArray(sources)) return {};
  const out: Partial<Record<SourceLang, string>> = {};
  for (const item of sources as unknown[]) {
    if (typeof item !== "object" || item === null) continue;
    const s = item as Record<string, unknown>;
    const code = SOURCE_LANGS.find((l) => l.code === s["code"])?.code;
    if (code === undefined || s["available"] !== false) continue;
    out[code] = t(UNAVAILABLE_KEYS[String(s["reason"])] ?? "source.unavailable.unknown");
  }
  return out;
}

/** The language to keep selected: the one picked, or the default when this machine can no longer process it. */
export const usableSource = (picked: SourceLang, unavailable: Unavailable): SourceLang =>
  unavailable[picked] === undefined ? picked : DEFAULT_SOURCE;

/** The two cue languages the window marks in a mixed talk: the short mark and the full name. */
export const cueMark = (lang: string, t: Translate = tZhTW): { readonly mark: string; readonly name: string } => {
  if (lang === "ja") return { mark: t("source.cue.ja.mark"), name: t("source.cue.ja.name") };
  if (lang === "en") return { mark: t("source.cue.en.mark"), name: t("source.cue.en.name") };
  return { mark: lang, name: lang };
};
