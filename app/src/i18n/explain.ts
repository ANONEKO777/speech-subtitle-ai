/**
 * The plain words for a failure whose own sentence is technical: a tool's output, a system error
 * number, or the path of a part that is not installed. The technical text stays as the detail.
 */
import { t } from "./index";
import type { Locale } from "./locale";
import { word } from "./notice";
import type { Said } from "./said";

type Rule =
  | { readonly kind: "file"; readonly key: "errors.fileUnopenable" | "errors.mediaUnreadable" | "errors.audioUnextracted"; readonly param: "path" | "video" }
  | { readonly kind: "components" };

const COMPONENTS: Rule = { kind: "components" };
const AUDIO: Rule = { kind: "file", key: "errors.audioUnextracted", param: "video" };

/** By the code of the outermost notice only: a notice that wraps one of these says more than it does. */
const RULES: Readonly<Record<string, Rule>> = {
  "shell.file.unreadable": { kind: "file", key: "errors.fileUnopenable", param: "path" },
  "audio.probeFailed": { kind: "file", key: "errors.mediaUnreadable", param: "video" },
  "audio.ffmpegStopped": AUDIO,
  "audio.ffmpegStoppedSilent": AUDIO,
  "resolve.programMissing": COMPONENTS,
  "resolve.modelMissing": COMPONENTS,
  "resolve.alignerMissing": COMPONENTS,
  "resolve.vadMissing": COMPONENTS,
  "resolve.vadMissingHint": COMPONENTS,
  "resolve.serverMissing": COMPONENTS,
  "resolve.llmFileMissing": COMPONENTS,
  "resolve.llmModelMissing": COMPONENTS,
  "server.programMissing": COMPONENTS,
  "server.modelMissing": COMPONENTS,
};

export interface Explained {
  readonly message: string;
  /** The technical text, or null when the message already is the whole text. */
  readonly detail: string | null;
  /** Whether the settings page is where this is put right. */
  readonly settings: boolean;
}

export function explain(said: Said, locale: Locale): Explained {
  const whole = word(said, locale);
  const asItCame: Explained = { message: whole, detail: null, settings: false };
  const notice = said.notices[0];
  const rule = notice && Object.hasOwn(RULES, notice.code) ? RULES[notice.code] : undefined;
  if (!notice || !rule) return asItCame;
  if (rule.kind === "components") return { message: t(locale, "errors.componentsMissing"), detail: whole, settings: true };
  const file = notice.params[rule.param];
  return typeof file === "string" ? { message: t(locale, rule.key, { file }), detail: whole, settings: false } : asItCame;
}
