import { NO_TERMS, type TermChoice, type TermConflict, type TermList, parseChoice } from "../api/termLists";
import { readStored, writeStored } from "../storage";

export const CHOICE_KEY = "vst.termLists.v1";

/** The lists last used for a translation, which the next import starts from. */
export function readLastChoice(): TermChoice {
  try {
    return parseChoice(JSON.parse(readStored(CHOICE_KEY) ?? "null"));
  } catch {
    return NO_TERMS;
  }
}

export function rememberChoice(choice: TermChoice): void {
  writeStored(CHOICE_KEY, JSON.stringify(choice));
}

export const sameChoice = (a: TermChoice, b: TermChoice): boolean => JSON.stringify(a) === JSON.stringify(b);

/** The choice without the lists that no longer exist, and without the picks that name one. The same object when nothing was dropped. */
export function pruneChoice(choice: TermChoice, lists: readonly TermList[]): TermChoice {
  const known = new Set(lists.map((l) => l.id));
  const kept = choice.lists.filter((id) => known.has(id));
  const prefer = Object.fromEntries(Object.entries(choice.prefer).filter(([, id]) => kept.includes(id)));
  const next = { lists: kept, prefer };
  return sameChoice(next, choice) ? choice : next;
}

/**
 * Turns a list on or off. The lists that are on keep the order of the library, which is the order the backend
 * follows for a term nobody picked. A pick of a list that went off is dropped.
 */
export function toggleList(choice: TermChoice, id: string, library: readonly TermList[]): TermChoice {
  const on = new Set(choice.lists);
  if (on.has(id)) on.delete(id);
  else on.add(id);
  const lists = library.filter((l) => on.has(l.id)).map((l) => l.id);
  return { lists, prefer: Object.fromEntries(Object.entries(choice.prefer).filter(([, list]) => on.has(list))) };
}

export const pickFor = (choice: TermChoice, key: string, listId: string): TermChoice => ({ ...choice, prefer: { ...choice.prefer, [key]: listId } });

/**
 * The conflicts of several subtitle languages as one list, a term once. A list that words the term differently in
 * two languages shows both wordings, because one pick of a list applies to every language of the request.
 */
export function mergeConflicts(perLanguage: readonly (readonly TermConflict[])[]): TermConflict[] {
  const merged = new Map<string, TermConflict>();
  for (const conflict of perLanguage.flat()) {
    const had = merged.get(conflict.key);
    if (!had) {
      merged.set(conflict.key, conflict);
      continue;
    }
    const options = [...had.options];
    for (const option of conflict.options) {
      const at = options.findIndex((o) => o.list === option.list);
      const found = options[at];
      if (!found) options.push(option);
      else if (!found.text.split(" / ").includes(option.text)) options[at] = { list: found.list, text: `${found.text} / ${option.text}` };
    }
    merged.set(conflict.key, { ...had, options });
  }
  return [...merged.values()];
}
