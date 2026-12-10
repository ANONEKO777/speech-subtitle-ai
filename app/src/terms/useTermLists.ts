import { useCallback, useEffect, useRef, useState } from "react";
import type { Backend } from "../api/client";
import { type TermChoice, type TermConflict, type TermList, fetchConflicts, fetchTermLists } from "../api/termLists";
import { type Said, said } from "../i18n/said";
import { mergeConflicts } from "./choice";

/** The lists of the library, or null before they are read. `reload` reads them again, such as when the picker opens. */
export interface TermLibrary {
  readonly lists: readonly TermList[] | null;
  readonly error: Said | null;
  readonly reload: () => void;
}

/**
 * Reads the library when the backend is there and each time `refresh` changes. A `lazy` library waits for its first
 * `reload`, such as the picker being opened, so a dialog that is never asked about term lists reads nothing.
 */
export function useTermLists(backend: Backend | null, refresh: unknown = 0, lazy = false): TermLibrary {
  const [lists, setLists] = useState<readonly TermList[] | null>(null);
  const [error, setError] = useState<Said | null>(null);
  const [turn, setTurn] = useState(0);
  const reload = useCallback(() => setTurn((n) => n + 1), []);
  useEffect(() => {
    if (!backend || (lazy && turn === 0)) return;
    let alive = true;
    fetchTermLists(backend).then(
      (found) => {
        if (!alive) return;
        setLists(found);
        setError(null);
      },
      (e: unknown) => alive && setError(said(e)),
    );
    return () => {
      alive = false;
    };
  }, [backend, refresh, turn, lazy]);
  return { lists, error, reload };
}

export interface Conflicts {
  readonly conflicts: readonly TermConflict[];
  readonly error: Said | null;
}

const NONE: Conflicts = { conflicts: [], error: null };

/**
 * The terms the lists that are on translate in more than one way, for each of `targets`. Nothing is asked while fewer
 * than two lists are on or no subtitle language is known. A pick changes `choice`, which asks again so that the
 * list the run would use is the one shown.
 */
export function useConflicts(backend: Backend | null, choice: TermChoice, targets: readonly string[]): Conflicts {
  const [found, setFound] = useState<{ readonly ask: string; readonly value: Conflicts } | null>(null);
  /* the request is the dependency, so a caller that builds `targets` anew on each render does not ask again */
  const ask = JSON.stringify([choice, targets]);
  const request = useRef({ choice, targets });
  request.current = { choice, targets };
  useEffect(() => {
    const { choice: now, targets: langs } = request.current;
    if (!backend || now.lists.length < 2 || langs.length === 0) return;
    let alive = true;
    Promise.all(langs.map((lang) => fetchConflicts(backend, now, lang))).then(
      (all) => alive && setFound({ ask, value: { conflicts: mergeConflicts(all), error: null } }),
      (e: unknown) => alive && setFound({ ask, value: { conflicts: [], error: said(e) } }),
    );
    return () => {
      alive = false;
    };
  }, [backend, ask]);
  return found?.ask === ask ? found.value : NONE;
}
