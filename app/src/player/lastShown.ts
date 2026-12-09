import { readStored, writeStored } from "../storage";

const KEY = "vst.shownLang.v1";

/** The subtitle language last on screen for each video, by project id. */
function all(): Readonly<Record<string, string>> {
  try {
    const o: unknown = JSON.parse(readStored(KEY) ?? "null");
    return typeof o === "object" && o !== null ? Object.fromEntries(Object.entries(o).filter((e): e is [string, string] => typeof e[1] === "string")) : {};
  } catch {
    return {};
  }
}

export const lastShown = (projectId: string): string | null => all()[projectId] ?? null;

export function rememberShown(projectId: string, lang: string): void {
  writeStored(KEY, JSON.stringify({ ...all(), [projectId]: lang }));
}
