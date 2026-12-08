import { type Translate, tZhTW } from "../i18n";
import { type Backend, asRecord, base } from "./client";
import { CHINESE, MIXED, type SourceLang, type Unavailable, offered, sourceLabel } from "./sourceLang";

/** What the backend guessed about the language of a video from a few short pieces of its audio. */
export interface Detection {
  /** What the audio holds, or null when it holds too little speech to say. */
  readonly detected: SourceLang | null;
  /** What to preselect: the detected language, or the main one when a mixed talk cannot be processed here. */
  readonly suggested: SourceLang | null;
  /** Why a mixed talk cannot be processed on this machine, when that is what was heard. */
  readonly mixedUnavailable: string | null;
  /** The share of clear pieces in the language that spoke most, from 0 to 1. */
  readonly confidence: number;
  /** Whether it is clear enough to preselect and to tell a person who chose differently. */
  readonly sure: boolean;
  readonly ja: number;
  readonly en: number;
}

/** A guess that did not come, came late or was refused. The picker stays as it is. */
export type Detected = Detection | "running" | "failed";

export const isDetection = (value: Detected | undefined): value is Detection => typeof value === "object";

const share = (shares: Record<string, unknown> | null, code: string): number => {
  const value = shares?.[code];
  return typeof value === "number" ? value : 0;
};

export function parseDetection(body: unknown): Detection | null {
  const o = asRecord(body);
  if (o === null || typeof o["confidence"] !== "number") return null;
  const shares = asRecord(o["shares"]);
  return {
    detected: offered(o["detected"]),
    suggested: offered(o["suggested"]),
    mixedUnavailable: typeof o["mixed_unavailable"] === "string" ? o["mixed_unavailable"] : null,
    confidence: o["confidence"],
    sure: o["sure"] === true,
    ja: share(shares, "ja"),
    en: share(shares, "en"),
  };
}

export const DETECT_TIMEOUT_MS = 25_000;

/** Asks the backend which language the video is in. Any failure, refusal or timeout is null, and then nothing is assumed about the video. */
export async function detectLanguage(b: Backend, videoPath: string, signal: AbortSignal): Promise<Detection | null> {
  try {
    const res = await fetch(`${base(b)}/api/languages/detect`, {
      method: "POST",
      signal,
      headers: { authorization: `Bearer ${b.token}`, "content-type": "application/json" },
      body: JSON.stringify({ video_path: videoPath, offer_chinese: true }),
    });
    return res.ok ? parseDetection(await res.json().catch(() => null)) : null;
  } catch {
    return null;
  }
}

const percent = (value: number): string => `${Math.round(value * 100)}%`;

/** The one line under the toolbar: what was heard, and how sure that is. Null when nothing was heard. */
export function detectLine(d: Detection, t: Translate = tZhTW): string | null {
  if (d.detected === null || d.suggested === null) return null;
  if (d.detected === MIXED) {
    const mix = t("detect.mix", { ja: percent(d.ja), en: percent(d.en) });
    return t(d.mixedUnavailable === null ? "detect.mixed" : "detect.mixedCannot", { mix });
  }
  const params = { source: sourceLabel(d.detected, t), percent: percent(d.confidence) };
  return d.sure ? t("detect.sure", params) : t("detect.unsure", params);
}

/**
 * The language a guess settles by itself, or null when it does not: it is not clear, this machine
 * cannot process it, or the talk holds two languages and only one of them could be processed here.
 */
export function sureLanguage(d: Detection, unavailable: Unavailable): SourceLang | null {
  if (!d.sure || d.suggested === null || d.mixedUnavailable !== null || unavailable[d.suggested] !== undefined) return null;
  return d.suggested;
}

export interface Hint {
  readonly text: string;
  readonly switchTo: SourceLang;
}

/**
 * What to tell a person whose choice differs from a clear guess, with the one-click switch. Null
 * when they agree, the guess is not clear, or the guess is a language the mixed choice already
 * covers: the person who picked mixed knows the talk has a stretch in English and in Japanese.
 */
export function hintFor(d: Detection, picked: SourceLang, unavailable: Unavailable, t: Translate = tZhTW): Hint | null {
  if (!d.sure || d.suggested === null || d.suggested === picked || unavailable[d.suggested] !== undefined) return null;
  if (picked === MIXED && d.suggested !== CHINESE) return null;
  const choice = sourceLabel(picked, t);
  if (d.suggested === MIXED && picked !== CHINESE) {
    return { text: t("detect.hintBoth", { choice }), switchTo: MIXED };
  }
  const heard = sourceLabel(d.suggested, t);
  return { text: t(d.detected === MIXED ? "detect.hintMostly" : "detect.hintSounds", { heard, choice }), switchTo: d.suggested };
}

/** What the import of a new video does about its language. */
export type Verdict =
  | { readonly kind: "wait" }
  | { readonly kind: "go"; readonly lang: SourceLang; readonly detected: boolean }
  /** Nothing was picked and nothing heard settles it, so only the person can say. */
  | { readonly kind: "ask"; readonly found: Detection | null }
  /** The person picked one language and the video clearly sounds like another. */
  | { readonly kind: "differs"; readonly picked: SourceLang; readonly hint: Hint };

/** `picked` is what the person chose by hand, or null. A language is never made up: with no pick and no clear guess the answer is to ask. */
export function judge(picked: SourceLang | null, found: Detected | undefined, unavailable: Unavailable, t: Translate = tZhTW): Verdict {
  if (found === undefined || found === "running") return { kind: "wait" };
  const heard = isDetection(found) ? found : null;
  if (picked === null) {
    const lang = heard && sureLanguage(heard, unavailable);
    return lang ? { kind: "go", lang, detected: true } : { kind: "ask", found: heard };
  }
  const hint = heard && hintFor(heard, picked, unavailable, t);
  return hint ? { kind: "differs", picked, hint } : { kind: "go", lang: picked, detected: false };
}

/** Why the person is asked, in words. */
export function askReason(heard: Detection | null, t: Translate = tZhTW): string {
  if (heard === null) return t("detect.failed");
  return detectLine(heard, t) ?? t("detect.noSpeech");
}

export const switchLabel = (code: SourceLang, t: Translate = tZhTW): string => t("detect.switch", { source: sourceLabel(code, t) });
