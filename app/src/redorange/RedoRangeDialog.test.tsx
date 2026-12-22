// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import type { Cue } from "../player/cues";
import { RedoRangeDialog } from "./RedoRangeDialog";

class Stream {
  static all: Stream[] = [];
  readonly listeners = new Map<string, (e: MessageEvent<string>) => void>();
  onerror: (() => void) | null = null;
  closed = false;
  constructor(readonly url: string) {
    Stream.all.push(this);
  }
  addEventListener(name: string, listener: (e: MessageEvent<string>) => void) {
    this.listeners.set(name, listener);
  }
  close() {
    this.closed = true;
  }
  emit(name: string, data: unknown) {
    this.listeners.get(name)?.({ data: JSON.stringify(data) } as MessageEvent<string>);
  }
}

const cue = (id: number, startS: number, endS: number): Cue => ({ id, startMs: startS * 1000, endMs: endS * 1000, src: `line ${id}`, lang: "ja", zh: `行 ${id}` });
/** A ten-minute talk with no subtitles from 2:00 to 4:30 and none after 9:00. */
const CUES: Cue[] = [cue(1, 0, 60), cue(2, 60, 120), cue(3, 270, 400), cue(4, 400, 540)];

interface Request {
  readonly method: string;
  readonly path: string;
  readonly body: unknown;
}

let requests: Request[];
/** What the fake backend answers, by method and path without the query. */
let replies: Record<string, { status: number; body: unknown }>;
let undoState: { start_ms: number; end_ms: number; made_at_ms: number } | null;

const planFor = (start: number, end: number) => ({
  start_ms: start,
  end_ms: end,
  cues_replaced: 0,
  edits_replaced: 0,
  languages: ["zh-TW", "en"],
  summary_exists: true,
  can_undo: undoState !== null,
  undo: undoState,
});

function fakeBackend(url: string, init: RequestInit = {}): Promise<Response> {
  const { pathname, searchParams } = new URL(url);
  const method = init.method ?? "GET";
  const body = typeof init.body === "string" ? JSON.parse(init.body) : null;
  requests.push({ method, path: pathname + (searchParams.size ? `?${searchParams}` : ""), body });
  const fixed = replies[`${method} ${pathname}`];
  if (fixed) return Promise.resolve(new Response(JSON.stringify(fixed.body), { status: fixed.status }));
  if (pathname.endsWith("/redo-range/plan")) {
    return Promise.resolve(new Response(JSON.stringify(planFor(Number(searchParams.get("start_ms")), Number(searchParams.get("end_ms"))))));
  }
  if (pathname.endsWith("/redo-range/undo")) {
    const had = undoState;
    undoState = null;
    return Promise.resolve(new Response(JSON.stringify(had ? { restored: true, start_ms: had.start_ms, end_ms: had.end_ms } : { restored: false, start_ms: 0, end_ms: 0 })));
  }
  if (pathname.endsWith("/redo-range")) return Promise.resolve(new Response(JSON.stringify({ id: "job-1", status: "queued" })));
  if (pathname.endsWith("/cancel")) return Promise.resolve(new Response(JSON.stringify({ ok: true })));
  return Promise.resolve(new Response("null", { status: 404 }));
}

const onChanged = vi.fn();
const onClose = vi.fn();
const onMakeSummary = vi.fn();
const behind = vi.fn();

function dialog(over: Partial<ComponentProps<typeof RedoRangeDialog>> = {}) {
  return (
    <I18nProvider initial="en">
      <RedoRangeDialog
        backend={{ port: 1, token: "t" }}
        projectId="p1"
        src="talk.mp4"
        durationMs={600_000}
        positionMs={150_000}
        cues={CUES}
        blocked={null}
        summaryBlocked={null}
        onChanged={onChanged}
        onMakeSummary={onMakeSummary}
        onClose={onClose}
        {...over}
      />
    </I18nProvider>
  );
}

const plans = () => requests.filter((r) => r.path.includes("/plan"));
const text = (id: string) => screen.getByTestId(id).textContent ?? "";
const value = (id: string) => (screen.getByTestId(id) as HTMLInputElement).value;
const key = (target: Element, name: string) => fireEvent.keyDown(target, { key: name });
const planned = () => waitFor(() => expect(screen.getByTestId("rr-plan").getAttribute("data-state")).toBe("ready"));

beforeEach(() => {
  requests = [];
  replies = {};
  undoState = null;
  Stream.all = [];
  vi.stubGlobal("EventSource", Stream);
  vi.stubGlobal("fetch", vi.fn(fakeBackend));
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true, get: () => 1000 });
  HTMLVideoElement.prototype.pause = () => undefined;
  HTMLVideoElement.prototype.play = () => Promise.resolve();
  HTMLCanvasElement.prototype.getContext = () => null;
  window.addEventListener("keydown", behind);
});

afterEach(() => {
  window.removeEventListener("keydown", behind);
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("recognizing a part again", () => {
  it("lists every stretch of 20 s or more without subtitles, up to the end of the video", () => {
    render(dialog());
    expect(screen.getAllByTestId("rr-hole").map((b) => b.textContent)).toEqual([
      "No subtitles from 2:00 to 4:30, 2 min 30 s",
      "No subtitles from 9:00 to 10:00, 1 min",
    ]);
  });

  it("prints a whole number of minutes without the seconds, and a part minute with them", () => {
    const talk = [cue(1, 0, 5), cue(2, 95, 100), cue(3, 220, 225), cue(4, 300, 310)];
    render(dialog({ cues: talk, durationMs: 310_000 }));
    expect(screen.getAllByTestId("rr-hole").map((b) => b.textContent)).toEqual([
      "No subtitles from 0:05 to 1:35, 1 min 30 s",
      "No subtitles from 1:40 to 3:40, 2 min",
      "No subtitles from 3:45 to 5:00, 1 min 15 s",
    ]);
  });

  it("opens on the hole the player was in, and asks the backend once what it would replace", async () => {
    render(dialog());
    expect([value("rr-in"), value("rr-out")]).toEqual(["2:00.000", "4:30.000"]);
    expect(screen.getAllByTestId("rr-hole")[0]?.getAttribute("aria-pressed")).toBe("true");
    await planned();
    expect(plans().map((r) => r.path)).toEqual(["/api/projects/p1/redo-range/plan?start_ms=120000&end_ms=270000"]);
    expect(text("rr-plan")).toBe(
      "This part has no subtitles yet. New lines are added where speech is found." +
        "The new lines are also translated into Traditional Chinese, English." +
        "Everything outside this part stays as it is, your edits included." +
        "The summary is not changed. You can make it again afterwards.",
    );
  });

  it("opens on 30 s from the player when it was not in a hole", () => {
    render(dialog({ positionMs: 30_000 }));
    expect([value("rr-in"), value("rr-out")]).toEqual(["0:30.000", "1:00.000"]);
  });

  it("opens on the part it was opened for, such as a row of the subtitle list, wherever the player is", async () => {
    render(dialog({ positionMs: 30_000, initialRange: { startMs: 540_000, endMs: 600_000 } }));
    expect([value("rr-in"), value("rr-out")]).toEqual(["9:00.000", "10:00.000"]);
    expect(screen.getAllByTestId("rr-hole")[1]?.getAttribute("aria-pressed")).toBe("true");
    await planned();
    expect(plans().map((r) => r.path)).toEqual(["/api/projects/p1/redo-range/plan?start_ms=540000&end_ms=600000"]);
  });

  it("selects a hole with one click and plans it", async () => {
    render(dialog({ positionMs: 30_000 }));
    fireEvent.click(screen.getAllByTestId("rr-hole")[1] as HTMLElement);
    expect([value("rr-in"), value("rr-out")]).toEqual(["9:00.000", "10:00.000"]);
    await planned();
    expect(plans().at(-1)?.path).toBe("/api/projects/p1/redo-range/plan?start_ms=540000&end_ms=600000");
    expect(plans()).toHaveLength(1);
  });

  it("says how many lines and hand edits are replaced, and that the part was widened to whole lines", async () => {
    replies["GET /api/projects/p1/redo-range/plan"] = {
      status: 200,
      body: { ...planFor(60_000, 400_000), cues_replaced: 2, edits_replaced: 1, summary_exists: false },
    };
    render(dialog());
    await planned();
    expect(text("rr-plan")).toBe(
      "The part is widened to 1:00 to 6:40, so no subtitle line is cut in half." +
        "2 subtitle lines in this part are replaced." +
        "The new lines are also translated into Traditional Chinese, English." +
        "1 line that you edited by hand is in this part and is replaced." +
        "Everything outside this part stays as it is, your edits included.",
    );
  });

  it("shows the backend's refusal of a part in words, and does not start", async () => {
    replies["GET /api/projects/p1/redo-range/plan"] = { status: 409, body: { detail: "a job is already running for this project", notices: [] } };
    render(dialog());
    await waitFor(() => expect(screen.getByTestId("rr-refused").textContent).toBe("a job is already running for this project"));
    expect((screen.getByTestId("rr-start") as HTMLButtonElement).disabled).toBe(true);
  });

  it("runs the part, follows its progress, and offers undo and a new summary when it is done", async () => {
    render(dialog());
    await planned();
    fireEvent.click(screen.getByTestId("rr-start"));
    await waitFor(() => expect(Stream.all).toHaveLength(1));
    expect(requests.find((r) => r.method === "POST")).toEqual({ method: "POST", path: "/api/projects/p1/redo-range", body: { start_ms: 120_000, end_ms: 270_000 } });
    expect(Stream.all[0]?.url).toContain("/api/jobs/job-1/events");
    const stream = Stream.all[0] as Stream;
    act(() => stream.emit("progress", { step: "asr", fraction: 0.5, overall: 0.4 }));
    expect(screen.getByTestId("rr-progress").getAttribute("data-percent")).toBe("40");
    expect((screen.getByTestId("rr-close") as HTMLButtonElement).disabled).toBe(true);
    key(screen.getByTestId("redo-range"), "Escape");
    expect(onClose).not.toHaveBeenCalled();

    undoState = { start_ms: 120_000, end_ms: 270_000, made_at_ms: 1 };
    act(() => stream.emit("done", { start_ms: 120_000, end_ms: 270_000, cues_before: 0, cues_after: 5, summary_stale: true, overall: 1 }));
    expect(text("rr-outcome")).toBe("Done. This part had 0 lines and now has 5 lines.");
    expect(screen.queryByTestId("rr-failed")).toBeNull();
    expect(onChanged).toHaveBeenCalledTimes(1);
    expect(stream.closed).toBe(true);
    await waitFor(() => expect(screen.getByTestId("rr-undo").textContent).toBe("Undo"));
    fireEvent.click(screen.getByTestId("rr-make-summary"));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(onMakeSummary).toHaveBeenCalledTimes(1);
  });

  it("says one line in the singular when the part had one and has one", async () => {
    render(dialog());
    await planned();
    fireEvent.click(screen.getByTestId("rr-start"));
    await waitFor(() => expect(Stream.all).toHaveLength(1));
    act(() => (Stream.all[0] as Stream).emit("done", { start_ms: 120_000, end_ms: 270_000, cues_before: 1, cues_after: 1, summary_stale: false, overall: 1 }));
    expect(text("rr-outcome")).toBe("Done. This part had 1 line and now has 1 line.");
  });

  it("warns after the done line which languages could not be translated and how many lines, when the job says so", async () => {
    render(dialog());
    await planned();
    fireEvent.click(screen.getByTestId("rr-start"));
    await waitFor(() => expect(Stream.all).toHaveLength(1));
    const failed_cues = { "zh-TW": [7, 9], en: [7] };
    act(() => (Stream.all[0] as Stream).emit("done", { start_ms: 120_000, end_ms: 270_000, cues_before: 2, cues_after: 4, summary_stale: false, failed_cues, overall: 1 }));
    expect(text("rr-outcome")).toBe("Done. This part had 2 lines and now has 4 lines.");
    expect(text("rr-failed")).toBe("3 new lines could not be translated into Traditional Chinese, English. The player marks them as failed translations, so you can try them again there.");
    expect(screen.getByTestId("rr-failed").getAttribute("data-error")).toBe("true");
    const statuses = Array.from(screen.getByTestId("rr-status").children).map((el) => el.getAttribute("data-testid"));
    expect(statuses.indexOf("rr-failed")).toBe(statuses.indexOf("rr-outcome") + 1);
  });

  it("names the one language and says one line in the singular", async () => {
    render(dialog());
    await planned();
    fireEvent.click(screen.getByTestId("rr-start"));
    await waitFor(() => expect(Stream.all).toHaveLength(1));
    act(() => (Stream.all[0] as Stream).emit("done", { start_ms: 120_000, end_ms: 270_000, cues_before: 0, cues_after: 1, summary_stale: false, failed_cues: { en: [3], "zh-TW": [] }, overall: 1 }));
    expect(text("rr-failed")).toBe("1 new line could not be translated into English. The player marks it as a failed translation, so you can try it again there.");
  });

  it("describes the start button by the plan text", async () => {
    render(dialog());
    await planned();
    const start = screen.getByTestId("rr-start");
    const id = start.getAttribute("aria-describedby");
    expect(id).toBeTruthy();
    expect(document.getElementById(id as string)).toBe(screen.getByTestId("rr-plan"));
  });

  it("puts the last part back with one undo, and says so", async () => {
    undoState = { start_ms: 120_000, end_ms: 270_000, made_at_ms: 1 };
    render(dialog());
    await planned();
    const undo = screen.getByTestId("rr-undo");
    expect(undo.textContent).toBe("Undo the last part recognized again (2:00 to 4:30)");
    fireEvent.click(undo);
    await waitFor(() => expect(text("rr-outcome")).toBe("The subtitles from 2:00 to 4:30 are back as they were."));
    expect(requests.filter((r) => r.path.endsWith("/undo"))).toHaveLength(1);
    expect(onChanged).toHaveBeenCalledTimes(1);
    await planned();
    expect(screen.queryByTestId("rr-undo")).toBeNull();
  });

  it("leaves the subtitles alone and says why when no speech was found", async () => {
    render(dialog());
    await planned();
    fireEvent.click(screen.getByTestId("rr-start"));
    await waitFor(() => expect(Stream.all).toHaveLength(1));
    const message = "no speech was found in this part, so nothing was changed";
    act(() => (Stream.all[0] as Stream).emit("failed", { error: message, error_notices: [{ code: "redo.noSpeech", params: {}, message }] }));
    expect(text("rr-outcome")).toBe("No speech was found in this part, so its subtitles were left as they were.");
    expect(screen.getByTestId("rr-outcome").getAttribute("role")).toBe("alert");
    expect(onChanged).not.toHaveBeenCalled();
    expect((screen.getByTestId("rr-close") as HTMLButtonElement).disabled).toBe(false);
  });

  it("stops the job on request and says the subtitles are as they were", async () => {
    render(dialog());
    await planned();
    fireEvent.click(screen.getByTestId("rr-start"));
    await waitFor(() => expect(Stream.all).toHaveLength(1));
    fireEvent.click(screen.getByTestId("rr-stop"));
    await waitFor(() => expect(requests.some((r) => r.path === "/api/jobs/job-1/cancel")).toBe(true));
    act(() => (Stream.all[0] as Stream).emit("cancelled", {}));
    expect(text("rr-outcome")).toBe("Stopped. The subtitles are as they were.");
    expect(onChanged).not.toHaveBeenCalled();
  });

  it("cannot start or undo while a rerun of the whole video holds it, and says why", async () => {
    undoState = { start_ms: 120_000, end_ms: 270_000, made_at_ms: 1 };
    render(dialog({ blocked: "This video is being recognized again" }));
    await planned();
    expect(text("rr-blocked")).toBe("This video is being recognized again");
    expect((screen.getByTestId("rr-start") as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByTestId("rr-undo") as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("its keys", () => {
  it("keeps keys from the player behind it, marks the edges with I and O, and closes on Escape", () => {
    render(dialog());
    const root = screen.getByTestId("redo-range");
    key(root, "ArrowRight");
    key(root, "o");
    expect(value("rr-out")).toBe("2:01.000");
    expect(behind).not.toHaveBeenCalled();
    key(root, "Escape");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("leaves a time field on Escape, dropping what was typed, and only the next Escape closes the dialog", () => {
    render(dialog());
    const root = screen.getByTestId("redo-range");
    const end = screen.getByTestId("rr-out");
    end.focus();
    fireEvent.change(end, { target: { value: "3:00" } });
    key(end, "Escape");
    expect(onClose).not.toHaveBeenCalled();
    expect(value("rr-out")).toBe("4:30.000");
    expect(document.activeElement).toBe(root);
    key(root, "Escape");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("takes a typed time, and refuses a wrong one with the reason", () => {
    render(dialog());
    const end = screen.getByTestId("rr-out");
    fireEvent.change(end, { target: { value: "1:00" } });
    key(end, "Enter");
    expect(text("rr-plan")).toBe("The end must come after the start.");
    fireEvent.change(end, { target: { value: "3:15" } });
    key(end, "Enter");
    expect(value("rr-out")).toBe("3:15.000");
  });

  it("leaves the focus on a control outside the dialog, such as a modal above it, when the dialog renders again", () => {
    const above = (
      <button type="button" data-testid="modal-above">
        Cancel
      </button>
    );
    const { rerender } = render(
      <>
        {dialog()}
        {above}
      </>,
    );
    const button = screen.getByTestId("modal-above");
    button.focus();
    rerender(
      <>
        {dialog({ blocked: "busy" })}
        {above}
      </>,
    );
    expect(document.activeElement).toBe(button);
  });
});
