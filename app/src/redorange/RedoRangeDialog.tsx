import { AudioLines, Crosshair, Pause, Play, Undo2, X } from "lucide-react";
import { type KeyboardEvent, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { type Backend, cancelJob } from "../api/client";
import { type RedoPlan, type RedoResult, fetchRedoPlan, parseRedoResult, startRedo, undoRedo } from "../api/redoRange";
import { useT } from "../i18n/I18nProvider";
import { languageName } from "../i18n/languageName";
import { type Said, said, word } from "../i18n/notice";
import type { Cue } from "../player/cues";
import { isArrow } from "../player/shortcuts";
import type { JobView } from "../progress/job";
import { keyCommand } from "../rangeburn/keys";
import { Overview, Timeline, type TimelineChange } from "../rangeburn/TimelineView";
import {
  MIN_RANGE_MS,
  type Media,
  type RangeProblem,
  type TimeRange,
  type View,
  clock,
  firstRange,
  fitView,
  keepInView,
  mark,
  parseClock,
  rangeProblem,
  reveal,
  zoomBy,
  zoomToRange,
} from "../rangeburn/timeline";
import { RerunFollower } from "../rerun/RerunFollower";
import { useModalKeys } from "../rerun/useModalKeys";
import { findHoles, holeAt } from "./holes";
import "../rangeburn/rangeburn.css";
import "./redorange.css";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  /** The address the video element plays. */
  readonly src: string;
  readonly durationMs: number;
  /** Where the player was when the dialog opened. */
  readonly positionMs: number;
  readonly cues: readonly Cue[];
  /** Why no part can be recognized again now, such as a rerun of the whole video, or null. */
  readonly blocked: string | null;
  /** Why the summary cannot be made now, or null. */
  readonly summaryBlocked: string | null;
  /** The subtitles on disk changed: a part was recognized again or put back. */
  readonly onChanged: () => void;
  readonly onMakeSummary: () => void;
  readonly onClose: () => void;
}

/** What the dialog is doing. Only `picking` and the endings let the range change start a new plan. */
type Phase =
  | { readonly kind: "picking" }
  | { readonly kind: "starting" }
  | { readonly kind: "running"; readonly jobId: string; readonly view: JobView; readonly stopping: boolean }
  | { readonly kind: "done"; readonly result: RedoResult | null }
  | { readonly kind: "failed"; readonly error: Said }
  | { readonly kind: "stopped" }
  | { readonly kind: "undoing" }
  | { readonly kind: "undone"; readonly range: TimeRange | null };

type Plan = { readonly kind: "loading" } | { readonly kind: "ready"; readonly plan: RedoPlan } | { readonly kind: "refused"; readonly error: Said };

type Field = "in" | "out";
const FRAME_MS = 1000 / 30;
const ZOOM_STEP = 1.6;
/** How long the range rests before the plan is asked for, so a drag asks once. */
export const PLAN_DELAY_MS = 300;

const busyPhase = (p: Phase) => p.kind === "starting" || p.kind === "running" || p.kind === "undoing";

/**
 * Recognizes a chosen part of the video again: the timeline with the cues, so a stretch without
 * subtitles shows as a gap, the stretches of 20 s or more listed as quick picks, what the backend
 * plans to replace, and the job's progress, its result and one undo.
 */
export function RedoRangeDialog(p: Props) {
  const { t, plural, locale } = useT();
  const root = useRef<HTMLDivElement>(null);
  const planId = useId();
  const close = useRef<HTMLButtonElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [phase, setPhase] = useState<Phase>({ kind: "picking" });
  const busy = busyPhase(phase);
  const modal = useModalKeys({ root, first: close, busy, onClose: p.onClose });
  // a button that is disabled or removed under the focus leaves it on the page body, where Escape and the keys do not reach the dialog
  // focus that sits on another control, such as a modal above this dialog, stays where it is
  useEffect(() => {
    const at = document.activeElement;
    if (!at || at === document.body) root.current?.focus();
  });

  const media: Media = useMemo(() => ({ durationMs: p.durationMs, frameMs: FRAME_MS }), [p.durationMs]);
  const holes = useMemo(() => findHoles(p.cues, p.durationMs), [p.cues, p.durationMs]);
  const [range, setRange] = useState<TimeRange>(() => holeAt(holes, p.positionMs) ?? firstRange(p.positionMs, media));
  const [view, setView] = useState<View | null>(null);
  const [playheadMs, setPlayheadMs] = useState(range.startMs);
  const [guideMs, setGuideMs] = useState<number | null>(null);
  const [playing, setPlaying] = useState<"no" | "free" | "range">("no");
  const [drafts, setDrafts] = useState<Partial<Record<Field, string>>>({});
  const [problem, setProblem] = useState<RangeProblem | { kind: "format" } | null>(null);
  const [plan, setPlan] = useState<Plan>({ kind: "loading" });
  /** Counts up when the subtitles on disk changed, so the plan is asked for again. */
  const [planTick, setPlanTick] = useState(0);
  const leaving = useRef(false);
  const panKey = useRef(false);
  const hours = p.durationMs >= 3_600_000;
  const at = (ms: number) => clock(ms, 0, hours);

  useEffect(() => {
    if (rangeProblem(range, media)) return;
    let live = true;
    setPlan({ kind: "loading" });
    const timer = window.setTimeout(() => {
      fetchRedoPlan(p.backend, p.projectId, range).then(
        (found) => live && setPlan({ kind: "ready", plan: found }),
        (e: unknown) => live && setPlan({ kind: "refused", error: said(e) }),
      );
    }, PLAN_DELAY_MS);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [p.backend, p.projectId, range, media, planTick]);

  const seek = useCallback(
    (ms: number) => {
      const to = Math.min(Math.max(0, ms), p.durationMs);
      setPlayheadMs(to);
      if (video.current) video.current.currentTime = to / 1000;
      return to;
    },
    [p.durationMs],
  );

  // while it plays the playhead follows the video and playing the part stops at its end
  const follow = useRef({ range, playing, media });
  follow.current = { range, playing, media };
  useEffect(() => {
    if (playing === "no") return;
    let handle = 0;
    const tick = () => {
      const el = video.current;
      const now = follow.current;
      if (el) {
        let ms = el.currentTime * 1000;
        if (now.playing === "range" && ms >= now.range.endMs) {
          el.pause();
          ms = now.range.endMs;
          el.currentTime = ms / 1000;
        }
        setPlayheadMs(ms);
        setView((v) => v && reveal(v, now.media, ms));
      }
      handle = requestAnimationFrame(tick);
    };
    handle = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(handle);
  }, [playing]);

  const play = (how: "free" | "range") => {
    const el = video.current;
    if (!el) return;
    if (how === "range" && (playheadMs < range.startMs || playheadMs >= range.endMs - 1)) seek(range.startMs);
    setPlaying(how);
    void el.play().catch(() => setPlaying("no"));
  };
  const togglePlay = () => (playing === "no" ? play(playheadMs >= range.startMs && playheadMs < range.endMs ? "range" : "free") : video.current?.pause());

  const changeRange = (next: TimeRange) => {
    if (busy) return;
    setRange(next);
    setDrafts({});
    setProblem(null);
    if (phase.kind !== "picking") setPhase({ kind: "picking" });
  };

  const pickHole = (hole: TimeRange) => {
    changeRange(hole);
    seek(hole.startMs);
    setView((v) => v && zoomToRange(v, media, hole));
  };

  const onTimeline = (c: TimelineChange) => {
    if (c.range && c.range !== range) changeRange(c.range);
    if (c.view) setView(c.view);
    if (c.playheadMs !== undefined) seek(c.playheadMs);
    if (c.guideMs !== undefined) setGuideMs(c.guideMs);
  };

  const onWidth = useCallback(
    (widthPx: number) => {
      if (widthPx <= 0) return;
      setView((v) => (v ? { ...v, widthPx } : zoomToRange(fitView(media, widthPx), media, range, 0.4)));
    },
    // the first view frames the range the dialog opened on; later changes of the range leave the view to the person
    [media],
  );

  const seekAndShow = (ms: number) => {
    const to = seek(ms);
    setView((v) => v && keepInView(v, media, to));
  };

  const typing = (target: EventTarget) => target instanceof HTMLInputElement && target.type === "text";
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    modal.onKeyDown(e);
    if (e.defaultPrevented || typing(e.target)) return;
    if (e.target instanceof HTMLInputElement && e.target.type === "range" && isArrow(e.key)) return;
    const command = keyCommand(e);
    if (!command) return;
    e.preventDefault();
    switch (command.kind) {
      case "mark":
        return changeRange(mark(range, command.edge, playheadMs, media));
      case "seek":
        return seekAndShow(playheadMs + command.ms);
      case "frame":
        video.current?.pause();
        return seekAndShow((Math.round(playheadMs / FRAME_MS) + command.dir) * FRAME_MS);
      case "jump":
        return seekAndShow(command.edge === "in" ? range.startMs : range.endMs);
      case "zoom":
        return view && setView(zoomBy(view, media, command.dir > 0 ? ZOOM_STEP : 1 / ZOOM_STEP, view.widthPx / 2));
      case "fit":
        return view && setView(fitView(media, view.widthPx));
      case "play":
        return togglePlay();
    }
  };

  const shown = (field: Field) => drafts[field] ?? clock(field === "in" ? range.startMs : range.endMs, 3, hours);
  const commit = (field: Field) => {
    const text = drafts[field];
    if (text === undefined) return;
    const ms = parseClock(text);
    if (ms === null) return setProblem({ kind: "format" });
    const next = field === "in" ? { ...range, startMs: ms } : { ...range, endMs: ms };
    const wrong = rangeProblem(next, media);
    if (wrong) return setProblem(wrong);
    changeRange(next);
    if (view) setView(reveal(view, media, field === "in" ? next.startMs : next.endMs));
  };

  const problemText = (() => {
    switch (problem?.kind) {
      case undefined:
        return null;
      case "format":
        return t("rangeBurn.err.format");
      case "order":
        return t("rangeBurn.err.order");
      case "short":
        return t("rangeBurn.err.short", { min: MIN_RANGE_MS / 1000 });
      case "past":
        return t("rangeBurn.err.past", { length: clock(problem.durationMs, 3, hours) });
    }
  })();

  const length = (ms: number) => {
    const seconds = Math.round(ms / 1000);
    const m = Math.floor(seconds / 60);
    if (m === 0) return t("redoRange.seconds", { s: seconds });
    return seconds % 60 === 0 ? t("redoRange.wholeMinutes", { m }) : t("redoRange.minutes", { m, s: seconds % 60 });
  };

  const onChanged = useRef(p.onChanged);
  onChanged.current = p.onChanged;
  const changed = useCallback(() => {
    onChanged.current();
    setPlanTick((n) => n + 1);
  }, []);

  /** The job being followed. A view of any other, or one after its end, is dropped. */
  const following = useRef<string | null>(null);
  const onJob = useCallback(
    (jobId: string, view: JobView) => {
      if (following.current !== jobId) return;
      switch (view.kind) {
        case "waiting":
        case "running":
          return setPhase((now) => (now.kind === "running" ? { ...now, view } : now));
        case "done":
          following.current = null;
          setPhase({ kind: "done", result: parseRedoResult(view.outcome) });
          return changed();
        case "failed":
          following.current = null;
          return setPhase({ kind: "failed", error: view.error });
        case "cancelled":
          following.current = null;
          return setPhase({ kind: "stopped" });
      }
    },
    [changed],
  );

  const ready = plan.kind === "ready" && problem === null && !rangeProblem(range, media);
  const start = async () => {
    if (!ready || busy || p.blocked !== null) return;
    root.current?.focus();
    video.current?.pause();
    setPhase({ kind: "starting" });
    try {
      const jobId = await startRedo(p.backend, p.projectId, range);
      following.current = jobId;
      setPhase({ kind: "running", jobId, view: { kind: "waiting" }, stopping: false });
    } catch (e) {
      setPhase({ kind: "failed", error: said(e) });
    }
  };

  const stop = () => {
    if (phase.kind !== "running" || phase.stopping) return;
    setPhase({ ...phase, stopping: true });
    cancelJob(p.backend, phase.jobId).catch(() => setPhase((now) => (now.kind === "running" ? { ...now, stopping: false } : now)));
  };

  const undo = async () => {
    if (busy || p.blocked !== null) return;
    root.current?.focus();
    setPhase({ kind: "undoing" });
    try {
      const { range: back } = await undoRedo(p.backend, p.projectId);
      setPhase({ kind: "undone", range: back });
      if (back) changed();
    } catch (e) {
      setPhase({ kind: "failed", error: said(e) });
    }
  };

  const planLines = (found: RedoPlan): string[] => {
    const names = found.languages.map((code) => languageName(locale, { code })).join(t("common.listSeparator"));
    const widened = found.range.startMs < range.startMs || found.range.endMs > range.endMs;
    return [
      ...(widened ? [t("redoRange.widened", { start: at(found.range.startMs), end: at(found.range.endMs) })] : []),
      found.cuesReplaced > 0 ? plural("redoRange.lines", found.cuesReplaced) : t("redoRange.noLines"),
      found.languages.length > 0 ? t("redoRange.langs", { langs: names }) : t("redoRange.noLangs"),
      ...(found.editsReplaced > 0 ? [plural("redoRange.edits", found.editsReplaced)] : []),
      t("redoRange.rest"),
      ...(found.summaryExists ? [t("redoRange.summaryKept")] : []),
    ];
  };

  const summaryExists = plan.kind === "ready" && plan.plan.summaryExists;
  const undoTarget = plan.kind === "ready" ? plan.plan.undo : null;
  const percent = phase.kind === "running" && phase.view.kind === "running" ? Math.round(phase.view.overall * 100) : 0;

  const outcome = (() => {
    switch (phase.kind) {
      case "done":
        return phase.result ? t("redoRange.done", { before: plural("redoRange.count", phase.result.cuesBefore), after: plural("redoRange.count", phase.result.cuesAfter) }) : null;
      case "failed":
        return word(phase.error, locale);
      case "stopped":
        return t("redoRange.stopped");
      case "undone":
        return phase.range ? t("redoRange.undone", { start: at(phase.range.startMs), end: at(phase.range.endMs) }) : t("redoRange.nothingToUndo");
      default:
        return null;
    }
  })();
  const failedCues = phase.kind === "done" && phase.result ? Object.entries(phase.result.failedCues) : [];
  const failedCount = failedCues.reduce((n, [, ids]) => n + ids.length, 0);
  const stale = phase.kind === "done" && phase.result?.summaryStale === true && summaryExists;

  const field = (name: Field, label: string, setLabel: string) => (
    <div className="rb-field">
      <label htmlFor={`rr-${name}`}>{label}</label>
      <input
        id={`rr-${name}`}
        type="text"
        inputMode="decimal"
        spellCheck={false}
        data-testid={`rr-${name}`}
        className="num"
        value={shown(name)}
        disabled={busy}
        aria-invalid={problem !== null && drafts[name] !== undefined}
        onChange={(e) => setDrafts((d) => ({ ...d, [name]: e.target.value }))}
        onBlur={() => {
          if (leaving.current) leaving.current = false;
          else commit(name);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commit(name);
          } else if (e.key === "Escape") {
            // Escape leaves the field and drops what was typed; the dialog closes on the next one
            e.preventDefault();
            leaving.current = true;
            setDrafts({});
            setProblem(null);
            root.current?.focus();
          }
        }}
      />
      <button type="button" className="ghost" data-testid={`rr-set-${name}`} title={setLabel} aria-label={setLabel} disabled={busy} onClick={() => changeRange(mark(range, name, playheadMs, media))}>
        <Crosshair className="icon" aria-hidden />
        {t("rangeBurn.setHere")}
      </button>
    </div>
  );

  return (
    <div className="modal rb-modal" role="dialog" aria-modal="true" aria-label={t("redoRange.title")} data-testid="redo-range" data-phase={phase.kind} ref={root} tabIndex={-1} onKeyDown={onKeyDown} onKeyUp={modal.onKeyUp}>
      <div className="modal-card rb-card rr-card">
        <div className="overlay-head">
          <AudioLines className="icon" aria-hidden />
          <h2>{t("redoRange.title")}</h2>
          <button type="button" className="ghost icon-button" ref={close} aria-label={t("common.close")} data-testid="rr-close" disabled={busy} onClick={p.onClose}>
            <X className="icon" aria-hidden />
          </button>
        </div>
        <p className="rb-hint">{t("redoRange.hint")}</p>

        <div className="rr-top">
          <div className="rb-preview rr-preview">
            <video
              ref={video}
              src={p.src}
              data-testid="rr-video"
              preload="auto"
              onLoadedMetadata={(e) => {
                if (e.currentTarget.currentTime === 0) e.currentTarget.currentTime = playheadMs / 1000;
              }}
              onClick={togglePlay}
              onPause={() => setPlaying("no")}
              onSeeked={(e) => playing === "no" && setPlayheadMs(e.currentTarget.currentTime * 1000)}
            />
          </div>
          <section className="rr-holes" aria-label={t("redoRange.holes")}>
            <h3>{t("redoRange.holes")}</h3>
            {holes.length === 0 ? (
              <p className="rb-hint" data-testid="rr-no-holes">
                {t("redoRange.noHoles")}
              </p>
            ) : (
              <ul data-testid="rr-holes">
                {holes.map((hole) => (
                  <li key={hole.startMs}>
                    <button
                      type="button"
                      className="ghost"
                      data-testid="rr-hole"
                      aria-pressed={hole.startMs === range.startMs && hole.endMs === range.endMs}
                      disabled={busy}
                      onClick={() => pickHole(hole)}
                    >
                      {t("redoRange.hole", { start: at(hole.startMs), end: at(hole.endMs), length: length(hole.endMs - hole.startMs) })}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <div className="rb-transport">
          <button type="button" className="ghost icon-button" data-testid="rr-play" aria-label={t(playing === "no" ? "rangeBurn.play" : "rangeBurn.pause")} title={t(playing === "no" ? "rangeBurn.play" : "rangeBurn.pause")} onClick={togglePlay}>
            {playing === "no" ? <Play className="icon" aria-hidden /> : <Pause className="icon" aria-hidden />}
          </button>
          <button type="button" className="ghost" data-testid="rr-play-range" onClick={() => play("range")}>
            <Play className="icon" aria-hidden />
            {t("rangeBurn.playRange")}
          </button>
          <span className="rb-clock num" data-testid="rr-clock">
            {clock(playheadMs, 3, hours)} / {clock(p.durationMs, 3, hours)}
          </span>
        </div>

        <Timeline
          media={media}
          view={view ?? fitView(media, 1)}
          range={range}
          cues={p.cues}
          offsetMs={0}
          playheadMs={playheadMs}
          guideMs={guideMs}
          snap
          panKey={panKey}
          onWidth={onWidth}
          onChange={onTimeline}
        />
        {view && <Overview media={media} view={view} range={range} playheadMs={playheadMs} onView={setView} />}

        <div className="rb-fields">
          {field("in", t("rangeBurn.start"), t("rangeBurn.setStartLabel"))}
          {field("out", t("rangeBurn.end"), t("rangeBurn.setEndLabel"))}
          <span className="rb-hint num" data-testid="rr-length">
            {clock(range.endMs - range.startMs, 3, hours)}
          </span>
        </div>

        <div className="rr-plan" id={planId} role="status" aria-live="polite" data-testid="rr-plan" data-state={problemText ? "error" : plan.kind}>
          {problemText ? (
            <p className="rb-note" data-error="true">
              {problemText}
            </p>
          ) : plan.kind === "loading" ? (
            <p className="rb-note">{t("redoRange.checking")}</p>
          ) : plan.kind === "refused" ? (
            <p className="rb-note" data-error="true" data-testid="rr-refused">
              {word(plan.error, locale)}
            </p>
          ) : (
            planLines(plan.plan).map((line) => (
              <p key={line} className="rb-note">
                {line}
              </p>
            ))
          )}
          {p.blocked !== null && (
            <p className="rb-note" data-error="true" data-testid="rr-blocked">
              {p.blocked}
            </p>
          )}
        </div>

        <div className="rb-footer">
          <div className="rb-status" data-testid="rr-status">
            {phase.kind === "running" && (
              <div className="rr-progress" data-testid="rr-progress" data-percent={percent}>
                <span>{t("redoRange.running")}</span>
                <div className="bar" role="progressbar" aria-label={t("redoRange.running")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
                  <div className="bar-fill" style={{ width: `${percent}%` }} />
                </div>
                <button type="button" className="ghost" data-testid="rr-stop" disabled={phase.stopping} onClick={stop}>
                  {t("redoRange.stop")}
                </button>
              </div>
            )}
            {outcome !== null && (
              <p className="rb-note" role={phase.kind === "failed" ? "alert" : "status"} data-error={phase.kind === "failed"} data-testid="rr-outcome">
                {outcome}
              </p>
            )}
            {failedCount > 0 && (
              <p className="rb-note" data-error="true" role="status" data-testid="rr-failed">
                {plural("redoRange.failed", failedCount, { langs: failedCues.map(([code]) => languageName(locale, { code })).join(t("common.listSeparator")) })}
              </p>
            )}
            {stale && (
              <p className="rb-note rr-stale" data-testid="rr-stale">
                {t("redoRange.summaryStale")}
                <button
                  type="button"
                  className="ghost"
                  data-testid="rr-make-summary"
                  disabled={p.summaryBlocked !== null}
                  title={p.summaryBlocked ?? undefined}
                  onClick={() => {
                    p.onClose();
                    p.onMakeSummary();
                  }}
                >
                  {t("redoRange.makeSummary")}
                </button>
              </p>
            )}
            {undoTarget && !busy && (
              <button
                type="button"
                className="ghost rr-undo"
                data-testid="rr-undo"
                disabled={p.blocked !== null}
                title={t("redoRange.undoLast", { start: at(undoTarget.range.startMs), end: at(undoTarget.range.endMs) })}
                onClick={() => void undo()}
              >
                <Undo2 className="icon" aria-hidden />
                {phase.kind === "done" ? t("redoRange.undo") : t("redoRange.undoLast", { start: at(undoTarget.range.startMs), end: at(undoTarget.range.endMs) })}
              </button>
            )}
          </div>
          <button type="button" className="primary" data-testid="rr-start" aria-describedby={planId} disabled={!ready || busy || p.blocked !== null} onClick={() => void start()}>
            <AudioLines className="icon" aria-hidden />
            {t("redoRange.start")}
          </button>
        </div>
        {phase.kind === "running" && <RerunFollower key={phase.jobId} backend={p.backend} jobId={phase.jobId} onView={onJob} />}
      </div>
    </div>
  );
}
