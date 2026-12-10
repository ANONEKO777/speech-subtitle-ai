// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CueEditor } from "./CueEditor";

const cue = { id: 1, startMs: 0, endMs: 1000, src: "ありがとう。", lang: "ja", zh: "" };
const hooks = { validate: () => null, refusal: null, onCommit: () => Promise.resolve(true), onCancel: () => undefined, onRetranslate: () => undefined, retranslateBlocked: null };

afterEach(cleanup);

describe("the editor's button that asks the model again", () => {
  it("drops the draft without saving it and asks for the line", () => {
    const onCommit = vi.fn(() => Promise.resolve(true));
    const onRetranslate = vi.fn();
    render(<CueEditor cue={cue} hooks={{ ...hooks, onCommit, onRetranslate }} marks={false} targetLang="en" />);
    fireEvent.change(screen.getByTestId("edit-text"), { target: { value: "draft" } });
    const button = screen.getByTestId("retranslate-line");
    fireEvent.blur(screen.getByTestId("edit-text"), { relatedTarget: button });
    fireEvent.click(button);
    expect(onRetranslate).toHaveBeenCalledTimes(1);
    expect(onCommit).not.toHaveBeenCalled();
  });

  it("is disabled with the reason while the model cannot be asked", () => {
    render(<CueEditor cue={cue} hooks={{ ...hooks, retranslateBlocked: "busy" }} marks={false} targetLang="en" />);
    const button = screen.getByTestId("retranslate-line") as HTMLButtonElement;
    expect([button.disabled, button.title]).toEqual([true, "busy"]);
  });
});
