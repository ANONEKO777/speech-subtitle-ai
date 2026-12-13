import { useContext } from "react";
import type { Cue, SubtitleMode } from "./cues";
import { type FailedKind, translationLang } from "./failures";
import { SpokenLang } from "./spokenLang";

interface Props {
  readonly cue: Cue | undefined;
  /** The index into the cue's `screens` of the one showing, or -1. */
  readonly screen: number;
  readonly mode: SubtitleMode;
  readonly zhFirst: boolean;
  /** The subtitle language. */
  readonly lang: string;
  readonly failed: FailedKind | undefined;
}

/** The lines of the subtitle showing, in the order and the modes the person chose: one paragraph each. */
export function SubtitleLines({ cue, screen, mode, zhFirst, lang, failed }: Props) {
  const spoken = useContext(SpokenLang);
  if (!cue) return null;
  const lines: Array<{ side: "src" | "zh"; lang: string; text: string; screens?: true }> = [];
  if (mode !== "zh") lines.push({ side: "src", lang: cue.lang, text: cue.src });
  if (mode !== "en") lines.push({ side: "zh", lang: translationLang(cue, lang, failed), text: cue.screens?.[screen]?.zh ?? cue.zh, screens: cue.screens && true });
  if (zhFirst) lines.reverse();
  return lines.map((line) => (
    <p key={line.side} data-lang={line.side} data-cue-lang={line.side === "src" ? line.lang : undefined} data-screens={line.screens} lang={spoken(line.lang)}>
      {line.text}
    </p>
  ));
}
