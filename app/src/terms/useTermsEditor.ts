import { type Dispatch, type SetStateAction, useState } from "react";
import { type ListDraft, fingerprint } from "./draft";

export type TermsView =
  | { readonly kind: "lists" }
  /** `id` is null for a list not saved yet. `base` is what the draft held when it was read or saved. */
  | { readonly kind: "edit"; readonly id: string | null; readonly draft: ListDraft; readonly base: string };

export const LISTS_VIEW: TermsView = { kind: "lists" };

export const editing = (id: string | null, draft: ListDraft): TermsView => ({ kind: "edit", id, draft, base: fingerprint(draft) });

export const isUnsaved = (view: TermsView): boolean => view.kind === "edit" && fingerprint(view.draft) !== view.base;

export interface TermsEditor {
  readonly view: TermsView;
  readonly setView: Dispatch<SetStateAction<TermsView>>;
  /** The draft holds changes that were not saved. */
  readonly unsaved: boolean;
}

/**
 * The term list the person is editing. The window holds it above the settings page, so leaving the settings by the side
 * navigation or for the home screen keeps the draft until it is saved or thrown away.
 */
export function useTermsEditor(): TermsEditor {
  const [view, setView] = useState<TermsView>(LISTS_VIEW);
  return { view, setView, unsaved: isUnsaved(view) };
}
