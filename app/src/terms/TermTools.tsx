import { SpellCheck } from "lucide-react";
import type { Backend } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { pruneChoice } from "./choice";
import { TermListPick } from "./TermListPick";
import type { TermFix } from "./useTermFix";
import type { ProjectTerms } from "./useChoice";
import type { TermLibrary } from "./useTermLists";

interface Props {
  readonly backend: Backend;
  readonly library: TermLibrary;
  readonly terms: ProjectTerms;
  /** The subtitle language on screen, which "Correct" works on and the differing terms are asked for. */
  readonly lang: string;
  readonly fix: TermFix;
  /** Why "Correct" cannot start now (another job holds the project), or null. The lists can still be changed. */
  readonly blocked: string | null;
  readonly onManage: () => void;
}

/** The two buttons of the player's language row: which term lists the video has on, and "Correct with term lists". */
export function TermTools({ backend, library, terms, lang, fix, blocked, onManage }: Props) {
  const { t } = useT();
  const choice = library.lists ? pruneChoice(terms.choice, library.lists) : terms.choice;
  const why = blocked ?? (fix.run ? t("terms.correct.running") : choice.lists.length === 0 ? t("terms.correct.needList") : null);
  return (
    <>
      <TermListPick backend={backend} library={library} choice={choice} onChange={terms.change} targets={[lang]} onManage={onManage} compact />
      <button
        type="button"
        className="ghost icon-button"
        data-testid="terms-correct"
        title={why ?? t("terms.correct.title")}
        aria-label={t("terms.correct")}
        disabled={why !== null}
        onClick={fix.start}
      >
        <SpellCheck className="icon" aria-hidden />
      </button>
    </>
  );
}
