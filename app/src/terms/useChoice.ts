import { useCallback, useEffect, useRef, useState } from "react";
import type { Backend } from "../api/client";
import { type TermChoice, type TermList, fetchProjectChoice, putProjectChoice, NO_TERMS } from "../api/termLists";
import { pruneChoice, readLastChoice, rememberChoice } from "./choice";

/**
 * The lists the next translation starts with: the ones last used, remembered in the window's storage. A list that no
 * longer exists is dropped once the library is known. A change is remembered at once.
 */
export function useLastChoice(lists: readonly TermList[] | null): readonly [TermChoice, (choice: TermChoice) => void] {
  const [choice, setChoice] = useState(readLastChoice);
  useEffect(() => {
    if (lists === null) return;
    setChoice((now) => {
      const kept = pruneChoice(now, lists);
      if (kept !== now) rememberChoice(kept);
      return kept;
    });
  }, [lists]);
  const change = useCallback((next: TermChoice) => {
    rememberChoice(next);
    setChoice(next);
  }, []);
  return [choice, change];
}

export interface ProjectTerms {
  /** The lists the project has on, as the backend keeps them. */
  readonly choice: TermChoice;
  readonly change: (choice: TermChoice) => void;
}

/**
 * The lists the open project has on: read when it opens, written when they change. Adding a language and running
 * recognition again use them on the backend, so nothing else is sent with those. A write that fails puts the old
 * choice back and says why through `onFailed`.
 */
export function useProjectTerms(backend: Backend | null, projectId: string | null, onFailed: (projectId: string, error: unknown) => void): ProjectTerms {
  const [choice, setChoice] = useState<TermChoice>(NO_TERMS);
  useEffect(() => {
    setChoice(NO_TERMS);
    if (!backend || projectId === null) return;
    let alive = true;
    fetchProjectChoice(backend, projectId).then(
      (found) => alive && setChoice(found),
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [backend, projectId]);
  const shown = useRef(choice);
  shown.current = choice;
  const change = useCallback(
    (next: TermChoice) => {
      if (!backend || projectId === null) return;
      const before = shown.current;
      rememberChoice(next);
      setChoice(next);
      putProjectChoice(backend, projectId, next).catch((e: unknown) => {
        setChoice((now) => (now === next ? before : now));
        onFailed(projectId, e);
      });
    },
    [backend, projectId, onFailed],
  );
  return { choice, change };
}
