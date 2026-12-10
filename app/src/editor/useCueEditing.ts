import { useCallback, useRef, useState } from "react";
import { ApiError, type Backend, fetchCues, fetchEditedIds, putCues } from "../api/client";
import type { Translate } from "../i18n";
import { useT } from "../i18n/I18nProvider";
import type { Cue } from "../player/cues";
import { type EditState, edited, fresh, replaceCues, sameCue, undoPlan, undone, withEdited } from "./state";
import { BACKEND_PROBLEM, type Draft, normalizeText, validateDraft } from "./validate";
import type { Locale } from "../i18n/locale";
import { said, word } from "../i18n/notice";

export interface Loaded {
  readonly cues: readonly Cue[];
  readonly editedIds: readonly number[];
}

export interface CueEditing {
  readonly state: EditState;
  readonly editingId: number | null;
  /** The reason the last save of the cue being edited failed, until the next save attempt. */
  readonly refusal: string | null;
  /** A failure that belongs to no cue, such as a refused undo. */
  readonly failure: string | null;
  readonly begin: (id: number) => void;
  readonly cancel: () => void;
  readonly validate: (id: number, draft: Draft) => string | null;
  /** Saves the draft. True when the edit is over: saved, or nothing changed. */
  readonly commit: (id: number, draft: Draft) => Promise<boolean>;
  readonly undo: () => Promise<void>;
  /** Takes the texts the backend saved for `ids`, such as lines the model translated again, as one change that undo puts back. A line whose text is already the saved one is left out of that change. Rejects when the saved cues cannot be read. */
  readonly adopt: (ids: readonly number[]) => Promise<void>;
}

const reason = (e: unknown, id: number, t: Translate, locale: Locale): string => {
  const worded = word(said(e), locale);
  if (!(e instanceof ApiError)) return t("editor.noBackend", { reason: worded });
  const own = e.problems.find((p) => p.id === id) ?? e.problems[0];
  if (own) {
    const key = BACKEND_PROBLEM[own.code];
    return key === undefined ? own.message : t(key);
  }
  const fileRefused = e.notices.some((n) => n.code.startsWith("download.locked") || n.code === "download.readOnly" || n.code === "rerun.filesInUse" || n.code === "rerun.swapNoSpace");
  return e.status === 409 && !fileRefused ? t("editor.busy", { reason: worded }) : worded;
};

/**
 * The cues of one project language and the edits made to them in this session. Every save sends
 * the whole list, which the backend checks again. `loaded` is a new object whenever the cues are
 * read afresh, such as after a change of language, and the edit state starts over then. A save that
 * is answered after that changes nothing here, so an old text never joins the new list.
 */
export function useCueEditing(backend: Backend, projectId: string, lang: string, loaded: Loaded, onSaved?: () => void): CueEditing {
  const { t, locale } = useT();
  const [state, setState] = useState(() => fresh(loaded.cues, loaded.editedIds));
  const [source, setSource] = useState(loaded);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const current = useRef(loaded);
  current.current = loaded;
  if (source !== loaded) {
    setSource(loaded);
    setState(fresh(loaded.cues, loaded.editedIds));
    setEditingId(null);
    setRefusal(null);
    setFailure(null);
  }

  const begin = useCallback((id: number) => {
    setEditingId(id);
    setRefusal(null);
    setFailure(null);
  }, []);
  const cancel = useCallback(() => {
    setEditingId(null);
    setRefusal(null);
  }, []);

  const validate = useCallback(
    (id: number, draft: Draft) => {
      const index = state.cues.findIndex((c) => c.id === id);
      return validateDraft(state.cues, index, draft, t)?.message ?? null;
    },
    [state.cues, t],
  );

  const commit = useCallback(
    async (id: number, draft: Draft): Promise<boolean> => {
      const before = state.cues.find((c) => c.id === id);
      if (!before) return true;
      const after: Cue = { ...before, zh: normalizeText(draft.zh), startMs: draft.startMs, endMs: draft.endMs };
      if (sameCue(before, after)) {
        cancel();
        return true;
      }
      if (validate(id, { ...draft, zh: after.zh })) return false;
      setRefusal(null);
      const from = current.current;
      try {
        await putCues(backend, projectId, lang, replaceCues(state.cues, [after]));
      } catch (e) {
        if (current.current !== from) return true;
        setRefusal(reason(e, id, t, locale));
        return false;
      }
      onSaved?.();
      // the backend cuts the screens of a translation, so those of the new text are read back
      const screens = before.screens && (await fetchCues(backend, projectId, lang).catch(() => [])).find((c) => c.id === id)?.screens;
      const marks = await fetchEditedIds(backend, projectId, lang).catch(() => null);
      if (current.current !== from) return true;
      setState((s) => {
        const next = edited(s, [{ ...after, screens }]);
        return marks ? withEdited(next, marks) : next;
      });
      setEditingId(null);
      setRefusal(null);
      setFailure(null);
      return true;
    },
    [backend, projectId, lang, state.cues, validate, cancel, t, locale, onSaved],
  );

  const undo = useCallback(async () => {
    const plan = undoPlan(state);
    if (!plan) return;
    const from = current.current;
    try {
      await putCues(backend, projectId, lang, plan.cues);
    } catch (e) {
      if (current.current !== from) return;
      setFailure(t("editor.undoFailed", { reason: reason(e, plan.restore[0]?.id ?? -1, t, locale) }));
      return;
    }
    onSaved?.();
    const marks = await fetchEditedIds(backend, projectId, lang).catch(() => null);
    if (current.current !== from) return;
    setState((s) => {
      const next = undone(s);
      return marks ? withEdited(next, marks) : next;
    });
    setEditingId(null);
    setFailure(null);
  }, [backend, projectId, lang, state, t, locale, onSaved]);

  const adopt = useCallback(
    async (ids: readonly number[]) => {
      if (ids.length === 0) return;
      const from = current.current;
      const [now, marks] = await Promise.all([fetchCues(backend, projectId, lang), fetchEditedIds(backend, projectId, lang).catch(() => null)]);
      if (current.current !== from) return;
      const wanted = new Set(ids);
      setState((s) => {
        const had = new Map(s.cues.map((c) => [c.id, c]));
        const next = edited(s, now.filter((c) => wanted.has(c.id) && !sameCue(had.get(c.id) ?? c, c)));
        return marks ? withEdited(next, marks) : next;
      });
      onSaved?.();
    },
    [backend, projectId, lang, onSaved],
  );

  return { state, editingId, refusal, failure, begin, cancel, validate, commit, undo, adopt };
}
