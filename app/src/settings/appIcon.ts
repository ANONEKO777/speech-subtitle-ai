import { invoke } from "@tauri-apps/api/core";
import table from "../../src-tauri/icons/palettes.json";
import type { PlainKey } from "../i18n";
import { type Said, said } from "../i18n/said";

const ART = import.meta.glob<string>("../../src-tauri/icons/source/*.svg", { eager: true, query: "?url", import: "default" });

export interface Palette {
  readonly id: string;
  /** The name in the catalog. A test fails while a palette has none. */
  readonly name: PlainKey;
  readonly art: string;
  readonly isDefault: boolean;
}

/** The colours of `icons/palettes.json`, which the shell and the icon generator follow too. */
export const PALETTES: readonly Palette[] = table.map((palette) => ({
  id: palette.id,
  name: `appicon.palette.${palette.id}` as PlainKey,
  art: ART[`../../src-tauri/icons/source/${palette.art}`] ?? "",
  isDefault: palette.default === true,
}));

export const readAppIcon = (): Promise<string> => invoke("app_icon");

let last: Promise<unknown> = Promise.resolve();

/**
 * Saves and shows a colour, and returns what could not be changed. Choices reach the shell one after
 * another, so the one picked last is the one kept.
 */
export function chooseAppIcon(id: string): Promise<Said[]> {
  const next = last.catch(() => undefined).then(async () => (await invoke<unknown[]>("set_app_icon", { id })).map(said));
  last = next;
  return next;
}
