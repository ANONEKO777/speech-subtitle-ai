import type { TermEntry, TermList, TermListBody } from "../api/termLists";

/** The spellings of one term share a cell and are told apart by this. */
export const SEPARATOR = "|";

/** What the backend accepts (`backend/core/term_lists.py`). */
export const LIMITS = { name: 100, text: 200, note: 500, entries: 5000 } as const;

/** One row of the table as it is typed. `key` stays with the row while rows come and go. */
export interface RowDraft {
  readonly key: number;
  readonly said: string;
  readonly wanted: Readonly<Record<string, string>>;
  readonly note: string;
}

export interface ListDraft {
  readonly name: string;
  readonly langs: readonly string[];
  readonly rows: readonly RowDraft[];
  readonly nextKey: number;
}

export const splitSaid = (text: string): string[] =>
  text
    .split(SEPARATOR)
    .map((part) => part.trim())
    .filter((part) => part !== "");

const joinSaid = (said: readonly string[]) => said.join(` ${SEPARATOR} `);

export function draftOf(list: TermList): ListDraft {
  return {
    name: list.name,
    langs: list.langs,
    rows: list.entries.map((e, key) => ({ key, said: joinSaid(e.said), wanted: e.wanted, note: e.note })),
    nextKey: list.entries.length,
  };
}

/** A new list, with one empty row ready to type in. */
export const blankDraft = (langs: readonly string[]): ListDraft => withRow({ name: "", langs, rows: [], nextKey: 0 });

export const withRow = (draft: ListDraft): ListDraft => ({
  ...draft,
  rows: [...draft.rows, { key: draft.nextKey, said: "", wanted: {}, note: "" }],
  nextKey: draft.nextKey + 1,
});

const isBlank = (row: RowDraft) => row.said.trim() === "" && row.note.trim() === "" && Object.values(row.wanted).every((text) => text.trim() === "");

/** The rows that hold something. A row nobody typed in is not an entry. */
export const filled = (draft: ListDraft): readonly RowDraft[] => draft.rows.filter((row) => !isBlank(row));

export function bodyOf(draft: ListDraft): TermListBody {
  return {
    name: draft.name.trim(),
    langs: draft.langs,
    entries: filled(draft).map((row): TermEntry => {
      const wanted = Object.fromEntries(
        draft.langs.flatMap((code) => {
          const text = (row.wanted[code] ?? "").trim();
          return text === "" ? [] : [[code, text] as const];
        }),
      );
      return { said: splitSaid(row.said), wanted, note: row.note.trim() };
    }),
  };
}

/** What the draft holds, for telling whether it changed since it was read or saved. Blank rows do not count. */
export const fingerprint = (draft: ListDraft): string => JSON.stringify(bodyOf(draft));

export type Problem =
  | { readonly code: "nameEmpty" }
  | { readonly code: "nameLong"; readonly limit: number }
  | { readonly code: "nameTaken" }
  | { readonly code: "tooMany"; readonly limit: number }
  | { readonly code: "spelling"; readonly row: number }
  /** `row` is null for the name. */
  | { readonly code: "newline"; readonly row: number | null }
  | { readonly code: "long"; readonly row: number; readonly limit: number };

const sameName = (a: string, b: string) => a.normalize("NFKC").trim().toLowerCase() === b.normalize("NFKC").trim().toLowerCase();

/**
 * What would make the backend refuse the draft, found before it is sent. `row` counts from 1 among the rows of the
 * table. `others` are the names of the other lists, which a name may not repeat.
 */
export function problemsOf(draft: ListDraft, others: readonly string[]): Problem[] {
  const found: Problem[] = [];
  const name = draft.name.trim();
  if (name === "") found.push({ code: "nameEmpty" });
  else if (name.length > LIMITS.name) found.push({ code: "nameLong", limit: LIMITS.name });
  else if (others.some((other) => sameName(other, name))) found.push({ code: "nameTaken" });
  if (/[\r\n]/.test(draft.name)) found.push({ code: "newline", row: null });
  if (filled(draft).length > LIMITS.entries) found.push({ code: "tooMany", limit: LIMITS.entries });
  draft.rows.forEach((row, at) => {
    if (isBlank(row)) return;
    const n = at + 1;
    if (splitSaid(row.said).length === 0) found.push({ code: "spelling", row: n });
    const cells = [
      ...splitSaid(row.said).map((text) => [text, LIMITS.text] as const),
      ...draft.langs.map((code) => [row.wanted[code] ?? "", LIMITS.text] as const),
      [row.note, LIMITS.note] as const,
    ];
    if ([row.said, row.note, ...draft.langs.map((code) => row.wanted[code] ?? "")].some((text) => /[\r\n]/.test(text))) found.push({ code: "newline", row: n });
    const over = cells.find(([text, limit]) => text.trim().length > limit);
    if (over) found.push({ code: "long", row: n, limit: over[1] });
  });
  return found;
}

/** Whether a row has the text in any of its cells, for the filter above the table. */
export const rowHas = (row: RowDraft, text: string): boolean => {
  const needle = text.trim().toLowerCase();
  return needle === "" || [row.said, row.note, ...Object.values(row.wanted)].some((cell) => cell.toLowerCase().includes(needle));
};
