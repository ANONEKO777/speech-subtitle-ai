import { type KeyboardEvent, type RefObject, useEffect } from "react";

const FOCUSABLE = ":is(button, select, input, summary, [tabindex=\"0\"]):not(:disabled)";

const isRadio = (el: Element | null): el is HTMLInputElement => el instanceof HTMLInputElement && el.type === "radio";

/** Where Tab stops. A group of radio buttons is one stop: the focused one, else the checked one, else the end it is entered from. */
function tabStops(root: HTMLElement, back: boolean): HTMLElement[] {
  const all = [...root.querySelectorAll<HTMLElement>(FOCUSABLE)];
  return all.filter((el) => {
    if (!isRadio(el)) return true;
    const group = all.filter(isRadio).filter((other) => other.name === el.name);
    return el === (group.find((o) => o === document.activeElement) ?? group.find((o) => o.checked) ?? group.at(back ? -1 : 0));
  });
}

interface Modal {
  readonly root: RefObject<HTMLElement | null>;
  /** Where the focus starts. */
  readonly first: RefObject<HTMLElement | null>;
  /** The work is under way, so Escape does not leave. */
  readonly busy: boolean;
  readonly onClose: () => void;
}

/**
 * The keyboard of a modal: it takes the focus and gives it back where it was, Tab stays inside,
 * Escape leaves unless something inside already took it, and no key reaches the screen behind. Spread the result on the modal's root.
 */
export function useModalKeys({ root, first, busy, onClose }: Modal) {
  useEffect(() => {
    const opener = document.activeElement;
    first.current?.focus();
    return () => {
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, [first]);
  const onKeyDown = (e: KeyboardEvent) => {
    e.stopPropagation();
    if (e.key === "Escape" && !busy && !e.defaultPrevented) {
      e.preventDefault();
      onClose();
    }
    if (e.key !== "Tab" || !root.current) return;
    const all = tabStops(root.current, e.shiftKey);
    const next = e.shiftKey ? all.at(-1) : all[0];
    const edge = e.shiftKey ? all[0] : all.at(-1);
    if (document.activeElement === edge || !all.includes(document.activeElement as HTMLElement)) {
      e.preventDefault();
      next?.focus();
    }
  };
  return { onKeyDown, onKeyUp: (e: KeyboardEvent) => e.stopPropagation() };
}
