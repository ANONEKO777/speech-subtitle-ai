import type { LanguageSet } from "../api/client";
import { targetLanguage } from "../api/targets";
import type { Translate } from "../i18n";
import { languageName } from "../i18n/languageName";
import type { Locale } from "../i18n/locale";
import { type Said, plainText, said } from "../i18n/notice";

/** The webview's own words for a request that got no answer say nothing to a person. */
export const whyFailed = (error: unknown, t: Translate): Said =>
  error instanceof TypeError && /fetch|load failed/i.test(error.message) ? plainText(t("rerun.noConnection")) : said(error);

export const dateTime = (ms: number, locale: Locale): string => new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(ms);

export const targetName = (set: LanguageSet, source: string, code: string, locale: Locale): string => languageName(locale, targetLanguage(set, source, code));

export const targetNames = (set: LanguageSet, source: string, codes: readonly string[], locale: Locale, t: Translate): string =>
  codes.map((code) => targetName(set, source, code, locale)).join(t("common.listSeparator"));
