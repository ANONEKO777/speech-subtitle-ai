import type { Translate } from "../i18n";
import type { Problem } from "./draft";

/** The sentence for a problem the check found, in the language of the window. */
export function problemText(problem: Problem, t: Translate): string {
  switch (problem.code) {
    case "nameEmpty":
      return t("terms.err.nameEmpty");
    case "nameLong":
      return t("terms.err.nameLong", { limit: problem.limit });
    case "nameTaken":
      return t("terms.err.nameTaken");
    case "tooMany":
      return t("terms.err.tooMany", { limit: problem.limit });
    case "spelling":
      return t("terms.err.spelling", { row: problem.row });
    case "newline":
      return problem.row === null ? t("terms.err.nameNewline") : t("terms.err.newline", { row: problem.row });
    case "long":
      return t("terms.err.long", { row: problem.row, limit: problem.limit });
  }
}

/** The rows, counting from 1, that a problem names. */
export const flaggedRows = (problems: readonly Problem[]): ReadonlySet<number> =>
  new Set(problems.flatMap((p) => ("row" in p && p.row !== null && p.row > 0 ? [p.row] : [])));

/** A name safe to give the save dialog: no folder, no character a file name may not hold. */
export function fileNameFor(name: string, extension: string): string {
  const safe = Array.from(name.trim(), (c) => (c.charCodeAt(0) < 32 || '\\/:*?"<>|'.includes(c) ? "_" : c)).join("").slice(0, 80).trim();
  return `${safe === "" || /^\.+$/.test(safe) ? "term-list" : safe}.${extension}`;
}
