import { type RefObject, useEffect, useLayoutEffect, useReducer } from "react";

/** The gap kept between a popover and the window edge. */
const EDGE = 8;

/**
 * Keeps an open popover inside the window: shifts it sideways when its place runs past an edge, and caps its height to
 * the room under its top (`--term-pop-room`) so it scrolls inside instead. It measures the popover where it would sit
 * unshifted and writes the result straight to the element, so the answer never depends on an earlier one and a render
 * cannot start another.
 */
export function useStayInView(open: boolean, popover: RefObject<HTMLElement | null>): void {
  const [, measureAgain] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    if (!open) return;
    window.addEventListener("resize", measureAgain);
    return () => window.removeEventListener("resize", measureAgain);
  }, [open]);
  useLayoutEffect(() => {
    const el = popover.current;
    if (!open || !el) return;
    el.style.translate = "";
    const { left, right, top } = el.getBoundingClientRect();
    const view = document.documentElement.clientWidth;
    const high = document.documentElement.clientHeight;
    const shift = Math.max(EDGE - left, Math.min(0, view - EDGE - right));
    el.style.translate = shift === 0 ? "" : `${shift}px`;
    el.style.setProperty("--term-pop-room", `${Math.max(0, high - top - EDGE)}px`);
  });
}
