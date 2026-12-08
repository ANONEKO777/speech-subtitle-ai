import { useRef } from "react";

const HOLD_MS = 600;

/**
 * Keeps a click from answering a question that has only just changed: the second click of a double
 * click lands on the same button, and the person has not read what it now does.
 */
export function useHold() {
  const until = useRef(0);
  return {
    hold: () => {
      until.current = performance.now() + HOLD_MS;
    },
    held: () => performance.now() < until.current,
  };
}
