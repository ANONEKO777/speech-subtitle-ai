/** The colours of the design tokens in `styles.css`, which a canvas cannot read as variables. */
export const INK = {
  ruler: "#121215",
  track: "#0b0b0d",
  tick: "rgb(255 255 255 / 0.22)",
  tickMajor: "rgb(255 255 255 / 0.45)",
  label: "#a3a3ab",
  cue: "#8a8a99",
  cueEdge: "rgb(0 0 0 / 0.35)",
  cueIn: "#d9a441",
  cueText: "#0d0d10",
  range: "rgb(240 178 62 / 0.14)",
  accent: "#f0b23e",
  playhead: "#ff6b6b",
  guide: "#5ad19a",
};

/** How much the part of the track outside the range is darkened. */
export const OUTSIDE_SHADE = 0.3;
export const OUTSIDE = `rgb(0 0 0 / ${OUTSIDE_SHADE})`;
