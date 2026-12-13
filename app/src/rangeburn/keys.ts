import type { PlainKey } from "../i18n";
import type { KeyLike } from "../player/shortcuts";

/** What a key press asks the range picker to do. */
export type Command =
  | { readonly kind: "mark"; readonly edge: "in" | "out" }
  | { readonly kind: "seek"; readonly ms: number }
  | { readonly kind: "frame"; readonly dir: 1 | -1 }
  | { readonly kind: "jump"; readonly edge: "in" | "out" }
  | { readonly kind: "zoom"; readonly dir: 1 | -1 }
  | { readonly kind: "fit" }
  | { readonly kind: "play" };

const SEEK_MS = 1000;
const SEEK_FAR_MS = 10_000;

/** The command for a key press anywhere in the picker but a text box or a range edge, or null. */
export function keyCommand(e: KeyLike): Command | null {
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  switch (key) {
    case "i":
      return { kind: "mark", edge: "in" };
    case "o":
      return { kind: "mark", edge: "out" };
    case "ArrowLeft":
      return { kind: "seek", ms: e.shiftKey ? -SEEK_FAR_MS : -SEEK_MS };
    case "ArrowRight":
      return { kind: "seek", ms: e.shiftKey ? SEEK_FAR_MS : SEEK_MS };
    case ",":
      return { kind: "frame", dir: -1 };
    case ".":
      return { kind: "frame", dir: 1 };
    case "Home":
      return { kind: "jump", edge: "in" };
    case "End":
      return { kind: "jump", edge: "out" };
    case "+":
    case "=":
      return { kind: "zoom", dir: 1 };
    case "-":
    case "_":
      return { kind: "zoom", dir: -1 };
    case "\\":
      return { kind: "fit" };
    case " ":
      return { kind: "play" };
    default:
      return null;
  }
}

/** How far an arrow key moves a focused range edge: one frame, or a second with Shift. */
export const edgeStep = (e: KeyLike, frameMs: number): number | null => {
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  const dir = e.key === "ArrowLeft" || e.key === "ArrowDown" ? -1 : e.key === "ArrowRight" || e.key === "ArrowUp" ? 1 : 0;
  return dir === 0 ? null : dir * (e.shiftKey ? 1000 : frameMs);
};

/** What the picker's key list shows. The keys are caps no language translates. */
export const RANGE_KEYS: readonly { readonly keys: string; readonly what: PlainKey }[] = [
  { keys: "I / O", what: "rangeBurn.key.mark" },
  { keys: "← / →", what: "rangeBurn.key.seek" },
  { keys: ", / .", what: "rangeBurn.key.frame" },
  { keys: "Home / End", what: "rangeBurn.key.jump" },
  { keys: "Space", what: "rangeBurn.key.play" },
  { keys: "+ / − / \\", what: "rangeBurn.key.zoom" },
  { keys: "Tab ← / →", what: "rangeBurn.key.edge" },
];

/** What the mouse does, one sentence each. */
export const RANGE_MOUSE: readonly PlainKey[] = ["rangeBurn.mouse.drag", "rangeBurn.mouse.wheel", "rangeBurn.mouse.pan", "rangeBurn.mouse.free"];
