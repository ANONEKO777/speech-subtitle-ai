/**
 * The plain words for a failure whose own sentence is technical: a tool's output, a system error
 * number, or the path of a part that is not installed. The technical text stays as the detail.
 */
import { t } from "./index";
import type { Locale } from "./locale";
import { word } from "./notice";
import type { Said } from "./said";

type Rule =
  | { readonly kind: "file"; readonly key: "errors.fileUnopenable" | "errors.mediaUnreadable" | "errors.audioUnextracted" | "errors.noSound"; readonly param: "path" | "video" }
  | { readonly kind: "components"; readonly key: "errors.componentsMissing" | "errors.componentsDamaged" };

const COMPONENTS: Rule = { kind: "components", key: "errors.componentsMissing" };
const DAMAGED: Rule = { kind: "components", key: "errors.componentsDamaged" };
const AUDIO: Rule = { kind: "file", key: "errors.audioUnextracted", param: "video" };

/** By the code of the outermost notice only: a notice that wraps one of these says more than it does. */
const RULES: Readonly<Record<string, Rule>> = {
  "shell.file.unreadable": { kind: "file", key: "errors.fileUnopenable", param: "path" },
  "audio.probeFailed": { kind: "file", key: "errors.mediaUnreadable", param: "video" },
  "audio.noAudioTrack": { kind: "file", key: "errors.noSound", param: "video" },
  "audio.ffmpegStopped": AUDIO,
  "audio.ffmpegStoppedSilent": AUDIO,
  "resolve.programMissing": COMPONENTS,
  "resolve.modelMissing": COMPONENTS,
  "resolve.alignerMissing": COMPONENTS,
  "resolve.vadDamaged": DAMAGED,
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

/** A host that cannot be reached, wherever it is quoted, without the system's own error, which becomes the detail. */
function offline(said: Said, locale: Locale): Explained | null {
  const reach = said.notices.find((n) => n.code === "download.unreachable");
  const { host, error } = reach?.params ?? {};
  if (!reach || typeof host !== "string" || typeof error !== "string") return null;
  const rest = word({ text: said.text, notices: said.notices.filter((n) => n !== reach) }, locale);
  return { message: rest.replaceAll(reach.message, () => t(locale, "errors.hostUnreachable", { host })), detail: error, settings: false };
}

export function explain(said: Said, locale: Locale): Explained {
  const unreached = offline(said, locale);
  if (unreached) return unreached;
  const whole = word(said, locale);
  const asItCame: Explained = { message: whole, detail: null, settings: false };
  const notice = said.notices[0];
  const rule = notice && Object.hasOwn(RULES, notice.code) ? RULES[notice.code] : undefined;
  if (!notice || !rule) return asItCame;
  if (rule.kind === "components") return { message: t(locale, rule.key), detail: whole, settings: true };
  const file = notice.params[rule.param];
  return typeof file === "string" ? { message: t(locale, rule.key, { file }), detail: whole, settings: false } : asItCame;
}
