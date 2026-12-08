/**
 * Words the sentences the backend and the shell send (`backend/core/notices.py`,
 * `src-tauri/src/notice.rs`). They send an English text and the notices inside it, each
 * `{ code, params, message }`. The window replaces each notice's English `message` inside the text
 * with the catalog's `notice.<code>`, and leaves a code it cannot word as it came.
 */
import { sourceLabel } from "../api/sourceLang";
import { type Key, type PlainKey, t, type Translate } from "./index";
import { CATALOGS } from "./catalog";
import { languageName } from "./languageName";
import type { Locale } from "./locale";
import type { Notice, Said } from "./said";
import backend from "./notices.backend.json";
import shell from "./notices.shell.json";

export type { Notice, Said } from "./said";
export { parseNotices, plainText, said, saidField, saidList, saidOrNull } from "./said";

type ParamKind = "text" | "list" | "language" | "source" | "clauses" | "word";

/** Every code a sender has, with the kind of each parameter. */
export const SENT: Readonly<Record<string, { readonly english: string; readonly params: Readonly<Record<string, string>> }>> = {
  ...backend,
  ...shell,
};

const SEPARATOR = { list: "common.listSeparator", clauses: "common.clauseSeparator" } as const;

function shownParam(kind: ParamKind, value: string | readonly string[], locale: Locale): string | null {
  if (kind === "list" || kind === "clauses") return Array.isArray(value) ? value.join(t(locale, SEPARATOR[kind])) : null;
  if (typeof value !== "string") return null;
  if (kind === "language") return languageName(locale, { code: value });
  if (kind === "source") return sourceLabel(value, ((key: PlainKey) => t(locale, key)) as Translate);
  if (kind !== "word") return value;
  return Object.hasOwn(CATALOGS[locale], `noticeWord.${value}`) ? backendWord(value, locale) : null;
}

/** One of the backend's fixed English words (a `word` parameter, a repair's action) in the language of the window, or as it came. */
export function backendWord(value: string, locale: Locale): string {
  const key = `noticeWord.${value}`;
  return Object.hasOwn(CATALOGS[locale], key) ? CATALOGS[locale][key as Key] : value;
}

/** The catalog's sentence for `notice`, or its English `message` when the code or a parameter is unknown. */
export function wordNotice(notice: Notice, locale: Locale): string {
  const key = `notice.${notice.code}`;
  const sent = Object.hasOwn(SENT, notice.code) ? SENT[notice.code] : undefined;
  if (sent === undefined || !Object.hasOwn(CATALOGS[locale], key)) return notice.message;
  let known = true;
  const worded = CATALOGS[locale][key as Key].replace(/\{(\w+)\}/g, (_, name: string) => {
    const value = notice.params[name];
    const shown = value === undefined ? null : shownParam(sent.params[name] as ParamKind, value, locale);
    if (shown === null) known = false;
    return shown ?? "";
  });
  return known ? worded : notice.message;
}

/** A quoted Chinese or Japanese sentence keeps its own full stop, so the join or the stop after it goes. */
const tidy = (text: string): string => text.replace(/。[。；]/g, "。");

/** The text in the language of the window. */
export const word = (said: Said, locale: Locale): string =>
  tidy(
    said.notices.reduce((text, notice) => {
      const shown = wordNotice(notice, locale);
      return text.replaceAll(notice.message, () => shown);
    }, said.text),
  );
