// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CueEditor } from "./CueEditor";
import type { Draft } from "./validate";

const cue = { id: 1, startMs: 0, endMs: 1000, src: "ありがとう。", lang: "ja", zh: "" };
const hooks = { validate: () => null, refusal: null, onCommit: () => Promise.resolve(true), onCancel: () => undefined, onRetranslate: () => undefined, retranslateBlocked: null };

afterEach(cleanup);

describe("the editor's button that asks the model again", () => {
  it("saves the draft as an edit before it asks for the line, so undo can put it back", async () => {
    const onCommit = vi.fn((_: Draft) => Promise.resolve(true));
    const onRetranslate = vi.fn();
    render(<CueEditor cue={cue} hooks={{ ...hooks, onCommit, onRetranslate }} marks={false} targetLang="en" />);
    fireEvent.change(screen.getByTestId("edit-text"), { target: { value: "draft" } });
    const button = screen.getByTestId("retranslate-line");
    fireEvent.blur(screen.getByTestId("edit-text"), { relatedTarget: button });
    fireEvent.click(button);
    await waitFor(() => expect(onRetranslate).toHaveBeenCalledTimes(1));
    expect(onCommit).toHaveBeenCalledTimes(1);
    expect(onCommit.mock.calls[0]?.[0]).toMatchObject({ zh: "draft" });
  });

  it("does not ask for the line while the draft cannot be saved", async () => {
    const onCommit = vi.fn(() => Promise.resolve(false));
    const onRetranslate = vi.fn();
    render(<CueEditor cue={cue} hooks={{ ...hooks, onCommit, onRetranslate }} marks={false} targetLang="en" />);
    fireEvent.change(screen.getByTestId("edit-text"), { target: { value: "draft" } });
    fireEvent.click(screen.getByTestId("retranslate-line"));
    await waitFor(() => expect(onCommit).toHaveBeenCalledTimes(1));
    expect(onRetranslate).not.toHaveBeenCalled();
  });

  it("is disabled with the reason while the model cannot be asked", () => {
    render(<CueEditor cue={cue} hooks={{ ...hooks, retranslateBlocked: "busy" }} marks={false} targetLang="en" />);
    const button = screen.getByTestId("retranslate-line") as HTMLButtonElement;
    expect([button.disabled, button.title]).toEqual([true, "busy"]);
  });
});
