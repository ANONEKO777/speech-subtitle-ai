import type { Cue } from "../player/cues";

/**
 * The cues on screen, which of them a person corrected (a rerun of translate keeps those), and
 * the earlier versions to go back to, newest last. One step of `undo` holds every cue one change
 * replaced: a hand edit replaces one, a request to translate lines again may replace several.
 * Undo lasts for the session only.
 */
export interface EditState {
  readonly cues: readonly Cue[];
  readonly edited: ReadonlySet<number>;
  readonly undo: readonly (readonly Cue[])[];
}

export const fresh = (cues: readonly Cue[], edited: Iterable<number>): EditState => ({
  cues,
  edited: new Set(edited),
  undo: [],
});

export const replaceCues = (cues: readonly Cue[], changed: readonly Cue[]): Cue[] => {
  const by = new Map(changed.map((c) => [c.id, c]));
  return cues.map((c) => by.get(c.id) ?? c);
};

export const sameCue = (a: Cue, b: Cue) => a.zh === b.zh && a.startMs === b.startMs && a.endMs === b.endMs;

/** The state after `after` replaced the cues of the same ids and the backend saved them. */
export function edited(state: EditState, after: readonly Cue[]): EditState {
  const ids = new Set(after.map((c) => c.id));
  const before = state.cues.filter((c) => ids.has(c.id));
  if (before.length === 0) return state;
  const marks = new Set(state.edited);
  for (const id of ids) marks.add(id);
  return { cues: replaceCues(state.cues, after), edited: marks, undo: [...state.undo, before] };
}

/** The cue list that undoing the last change would save, or null when there is nothing to undo. */
export function undoPlan(state: EditState): { readonly cues: Cue[]; readonly restore: readonly Cue[] } | null {
  const restore = state.undo.at(-1);
  return restore ? { cues: replaceCues(state.cues, restore), restore } : null;
}

/** The state after the backend saved the plan from `undoPlan`. */
export function undone(state: EditState): EditState {
  const plan = undoPlan(state);
  return plan ? { ...state, cues: plan.cues, undo: state.undo.slice(0, -1) } : state;
}

/** The marks as the backend now records them, which drop a cue that was put back to the translator's text. */
export const withEdited = (state: EditState, ids: Iterable<number>): EditState => ({ ...state, edited: new Set(ids) });
