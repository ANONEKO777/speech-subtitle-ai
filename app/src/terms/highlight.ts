export interface Piece {
  readonly text: string;
  /** The piece is one of the terms. */
  readonly hit: boolean;
}

/** `text` cut into the stretches that are one of `terms` and the stretches between them. The longest term wins where two overlap. */
export function highlight(text: string, terms: readonly string[]): Piece[] {
  const words = [...new Set(terms)].filter((w) => w !== "").sort((a, b) => b.length - a.length);
  const pieces: Piece[] = [];
  let plain = "";
  let at = 0;
  while (at < text.length) {
    const word = words.find((w) => text.startsWith(w, at));
    if (word === undefined) {
      plain += text[at];
      at += 1;
      continue;
    }
    if (plain !== "") pieces.push({ text: plain, hit: false });
    plain = "";
    pieces.push({ text: word, hit: true });
    at += word.length;
  }
  if (plain !== "") pieces.push({ text: plain, hit: false });
  return pieces;
}
