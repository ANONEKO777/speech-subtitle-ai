import { BookMarked, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Backend } from "../api/client";
import type { TermChoice } from "../api/termLists";
import { useT } from "../i18n/I18nProvider";
import { word } from "../i18n/notice";
import { pickFor, toggleList } from "./choice";
import { useStayInView } from "./useStayInView";
import { type TermLibrary, useConflicts } from "./useTermLists";

interface Props {
  readonly backend: Backend | null;
  readonly library: TermLibrary;
  readonly choice: TermChoice;
  readonly onChange: (choice: TermChoice) => void;
  /** The subtitle languages the translation is into, for the terms two lists word differently. Empty when none is known. */
  readonly targets: readonly string[];
  readonly onManage: () => void;
  /** An icon with a count, for the narrow row of the player. */
  readonly compact?: boolean;
  /** Why the choice cannot change now, or null. */
  readonly blocked?: string | null;
}

/**
 * The term lists a translation uses: a button that says how many are on, and a popover with a checkbox for each list.
 * With two or more lists on, a term that they word differently shows each wording to pick from before the run.
 */
export function TermListPick({ backend, library, choice, onChange, targets, onManage, compact = false, blocked = null }: Props) {
  const { t, plural, locale } = useT();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  useStayInView(open, pop);
  const { conflicts, error } = useConflicts(backend, choice, targets);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("pointerdown", away);
    return () => window.removeEventListener("pointerdown", away);
  }, [open]);
  const lists = library.lists ?? [];
  const nameOf = (id: string) => lists.find((l) => l.id === id)?.name ?? id;
  const on = choice.lists.length;
  const state = on === 0 ? t("terms.pick.off") : plural("terms.pick.on", on);
  const title = blocked ?? t(compact ? "terms.pick.titleCompact" : "terms.pick.title", { state });
  return (
    <div
      className="menu term-pick"
      ref={root}
      data-compact={compact}
      onKeyDown={(e) => {
        if (e.key === "Escape" && open) {
          e.stopPropagation();
          setOpen(false);
        }
      }}
    >
      <button
        type="button"
        className={compact ? "ghost icon-button term-pick-button" : "term-pick-button"}
        data-testid="term-pick"
        data-on={on}
        data-conflicts={conflicts.length}
        title={title}
        aria-label={t("terms.pick.aria", { state })}
        aria-haspopup="true"
        aria-expanded={open}
        disabled={blocked !== null}
        onClick={() => {
          if (!open) library.reload();
          setOpen((v) => !v);
        }}
      >
        <BookMarked className="icon" aria-hidden />
        {compact ? (
          on > 0 && <span className="term-pick-count">{on}</span>
        ) : (
          <>
            <span className="collapsible">{t("terms.pick.prefix")}</span>
            <span>{state}</span>
          </>
        )}
        {conflicts.length > 0 && <TriangleAlert className="icon term-pick-warn" aria-hidden />}
      </button>
      {open && (
        <div className="menu-list term-pop" ref={pop} role="group" aria-label={t("terms.pick.heading")} data-testid="term-pick-popover">
          <p className="term-pop-title">{t("terms.pick.heading")}</p>
          {library.error && (
            <p className="term-pop-note bad" role="alert" data-testid="term-pick-error">
              {t("terms.pick.failed", { reason: word(library.error, locale) })}
            </p>
          )}
          {library.lists !== null && lists.length === 0 && <p className="term-pop-note">{t("terms.pick.empty")}</p>}
          {lists.map((list) => (
            <label key={list.id} className="term-pop-list">
              <input
                type="checkbox"
                data-testid={`term-pick-list-${list.id}`}
                checked={choice.lists.includes(list.id)}
                onChange={() => onChange(toggleList(choice, list.id, lists))}
              />
              <span className="term-pop-name">{list.name}</span>
              <span className="term-pop-size">{plural("terms.count", list.entries.length)}</span>
            </label>
          ))}
          {lists.length > 0 && <p className="term-pop-note">{t("terms.pick.hint")}</p>}
          {conflicts.length > 0 && (
            <div className="term-conflicts" data-testid="term-conflicts" role="group" aria-label={t("terms.conflict.heading")}>
              <p className="term-pop-note warn" data-testid="term-conflicts-intro">
                <TriangleAlert className="icon" aria-hidden />
                <span>{plural("terms.conflict.intro", conflicts.length)}</span>
              </p>
              {conflicts.map((conflict) => (
                <fieldset key={conflict.key} className="term-conflict" data-testid={`term-conflict-${conflict.key}`}>
                  <legend>{conflict.term}</legend>
                  {conflict.options.map((option) => (
                    <label key={option.list}>
                      <input
                        type="radio"
                        name={`term-conflict-${conflict.key}`}
                        data-testid={`term-conflict-${conflict.key}-${option.list}`}
                        checked={conflict.chosen === option.list}
                        onChange={() => onChange(pickFor(choice, conflict.key, option.list))}
                      />
                      <span className="term-conflict-list">{nameOf(option.list)}</span>
                      <span className="term-conflict-text">{option.text}</span>
                    </label>
                  ))}
                </fieldset>
              ))}
            </div>
          )}
          {error && (
            <p className="term-pop-note bad" role="alert" data-testid="term-conflicts-error">
              {t("terms.conflict.failed", { reason: word(error, locale) })}
            </p>
          )}
          <button
            type="button"
            className="ghost term-pop-manage"
            data-testid="term-pick-manage"
            onClick={() => {
              setOpen(false);
              onManage();
            }}
          >
            {t("terms.pick.manage")}
          </button>
        </div>
      )}
    </div>
  );
}
