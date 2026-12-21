import { Crosshair, Film, Magnet, Maximize2, Pause, Play, Repeat, X, ZoomIn, ZoomOut } from "lucide-react";
import { type CSSProperties, type KeyboardEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import type { Backend } from "../api/client";
import { type Look, fetchMedia } from "../api/library";
import { useT } from "../i18n/I18nProvider";
import type { Cue, SubtitleMode } from "../player/cues";
import type { FailedKind } from "../player/failures";
import { isArrow } from "../player/shortcuts";
import { SubtitleLines } from "../player/SubtitleLines";
import { useActiveCue } from "../player/useActiveCue";
import { useModalKeys } from "../rerun/useModalKeys";
import { type Command, RANGE_KEYS, RANGE_MOUSE, keyCommand } from "./keys";
import { Overview, Timeline, type TimelineChange } from "./TimelineView";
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
  zoomFromShare,
  zoomShare,
  zoomToRange,
} from "./timeline";
import "./rangeburn.css";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  /** The address the video element plays. */
  readonly src: string;
  readonly durationMs: number;
  /** Where the player was when the picker opened. */
  readonly positionMs: number;
  readonly cues: readonly Cue[];
  readonly offsetMs: number;
  readonly lang: string;
  readonly mode: SubtitleMode;
  readonly zhFirst: boolean;
  readonly color: string;
  readonly failed: ReadonlyMap<number, FailedKind>;
  /** How the burned subtitle will look, from the player's settings. */
  readonly look: () => Look;
  /** A burn is running, this one or another, so no second can start. */
  readonly busy: boolean;
  /** The burn's progress card and the toast of its result, shown inside the picker while it is open. */
  readonly status: ReactNode;
  readonly onExport: (range: TimeRange) => Promise<void>;
  readonly onClose: () => void;
}

type Field = "in" | "out" | "length";
const ZOOM_STEP = 1.6;
/** The frame length used until the backend has said the video's own frame rate. */
const FALLBACK_FRAME_MS = 1000 / 30;

function sizeText(bytes: number, t: ReturnType<typeof useT>["t"]): string {
  return bytes >= 1e9 ? t("rangeBurn.gb", { n: (bytes / 1e9).toFixed(1) }) : t("rangeBurn.mb", { n: Math.max(0.1, bytes / 1e6).toFixed(1) });
}

/**
 * The range picker for a burned-in export of part of the video: a preview with the subtitle as it
 * will be burned, a zoomable timeline with the cues, the two edges and numeric fields, and the
 * export button. Keys stay inside it while it is open.
 */
export function RangeBurnDialog(p: Props) {
  const { t } = useT();
  const root = useRef<HTMLDivElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const modal = useModalKeys({ root, first: close, busy: false, onClose: p.onClose });
  // a message in the status area, such as the Open folder button, can leave with the focus on the page body; Escape needs the focus inside the dialog
  // focus that sits on another control, such as a modal above this dialog, stays where it is
  useEffect(() => {
    const at = document.activeElement;
    if (!at || at === document.body) root.current?.focus();
  });
  const [frameMs, setFrameMs] = useState(FALLBACK_FRAME_MS);
  const [sizeBytes, setSizeBytes] = useState<number | null>(null);
  const media: Media = { durationMs: p.durationMs, frameMs };
  const [range, setRange] = useState<TimeRange>(() => firstRange(p.positionMs, media));
  const [view, setView] = useState<View | null>(null);
  const [playheadMs, setPlayheadMs] = useState(range.startMs);
  const [guideMs, setGuideMs] = useState<number | null>(null);
  const [snap, setSnap] = useState(true);
  const [loop, setLoop] = useState(false);
  const [playing, setPlaying] = useState<"no" | "free" | "range">("no");
  const [drafts, setDrafts] = useState<Partial<Record<Field, string>>>({});
  const [problem, setProblem] = useState<RangeProblem | { kind: "format" } | null>(null);
  const [said, setSaid] = useState("");
  const [starting, setStarting] = useState(false);
  const [pictureH, setPictureH] = useState(0);
  const [shape, setShape] = useState(16 / 9);
  const leaving = useRef(false);
  const panKey = useRef(false);
  const panned = useRef(false);
  const hours = p.durationMs >= 3_600_000;

  useEffect(() => {
    let live = true;
    fetchMedia(p.backend, p.projectId).then(
      (facts) => {
        if (!live) return;
        if (facts.frameRate) setFrameMs(1000 / facts.frameRate);
        setSizeBytes(facts.sizeBytes);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [p.backend, p.projectId]);

  const { cue: active, screen } = useActiveCue(video, p.cues, p.offsetMs);
  const cue = active >= 0 ? p.cues[active] : undefined;

  useEffect(() => {
    const el = video.current;
    if (!el) return;
    const measure = () => {
      const box = el.clientHeight;
      if (el.videoWidth > 0 && el.videoHeight > 0) setShape(el.videoWidth / el.videoHeight);
      setPictureH(el.videoWidth > 0 ? Math.min(box, (el.clientWidth * el.videoHeight) / el.videoWidth) : box);
    };
    const seen = new ResizeObserver(measure);
    seen.observe(el);
    el.addEventListener("loadedmetadata", measure);
    return () => {
      seen.disconnect();
      el.removeEventListener("loadedmetadata", measure);
    };
  }, []);

  const seek = useCallback(
    (ms: number) => {
      const at = Math.min(Math.max(0, ms), p.durationMs);
      setPlayheadMs(at);
      if (video.current) video.current.currentTime = at / 1000;
      return at;
    },
    [p.durationMs],
  );
  // A key that moves the playhead off the screen scrolls the timeline the least that brings it back. A click or a scrub stays put.
  const seekAndShow = (ms: number) => {
    const at = seek(ms);
    setView((v) => v && keepInView(v, media, at));
  };

  // While it plays the playhead follows the video, the timeline pages along, and playing the range stops or loops at its end.
  const follow = useRef({ range, loop, playing, media });
  follow.current = { range, loop, playing, media };
  useEffect(() => {
    if (playing === "no") return;
    let handle = 0;
    const tick = () => {
      const el = video.current;
      const now = follow.current;
      if (el) {
        let ms = el.currentTime * 1000;
        if (now.playing === "range" && ms >= now.range.endMs) {
          if (now.loop) {
            ms = now.range.startMs;
            el.currentTime = ms / 1000;
          } else {
            el.pause();
            ms = now.range.endMs;
            el.currentTime = ms / 1000;
          }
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

  const changeRange = (next: TimeRange, announce?: "in" | "out") => {
    setRange(next);
    setDrafts({});
    setProblem(null);
    if (announce) setSaid(t(announce === "in" ? "rangeBurn.said.in" : "rangeBurn.said.out", { time: clock(announce === "in" ? next.startMs : next.endMs, 3, hours) }));
  };

  const onTimeline = (c: TimelineChange) => {
    if (c.range && c.range !== range) changeRange(c.range, c.nudged);
    if (c.view) {
      setView(c.view);
      if (panKey.current) panned.current = true;
    }
    if (c.playheadMs !== undefined) seek(c.playheadMs);
    if (c.guideMs !== undefined) setGuideMs(c.guideMs);
  };

  const onWidth = useCallback(
    (widthPx: number) => {
      if (widthPx <= 0) return;
      setView((v) => {
        if (v) return { ...v, widthPx };
        const first = firstRange(p.positionMs, { durationMs: p.durationMs, frameMs: FALLBACK_FRAME_MS });
        const whole = fitView({ durationMs: p.durationMs, frameMs: FALLBACK_FRAME_MS }, widthPx);
        return zoomToRange(whole, { durationMs: p.durationMs, frameMs: FALLBACK_FRAME_MS }, first, 0.4);
      });
    },
    [p.positionMs, p.durationMs],
  );

  const run = (c: Command) => {
    switch (c.kind) {
      case "mark":
        return changeRange(mark(range, c.edge, playheadMs, media), c.edge);
      case "seek":
        return seekAndShow(playheadMs + c.ms);
      case "frame":
        video.current?.pause();
        return seekAndShow((Math.round(playheadMs / frameMs) + c.dir) * frameMs);
      case "jump":
        return seekAndShow(c.edge === "in" ? range.startMs : range.endMs);
      case "zoom":
        return view && setView(zoomBy(view, media, c.dir > 0 ? ZOOM_STEP : 1 / ZOOM_STEP, view.widthPx / 2));
      case "fit":
        return view && setView(fitView(media, view.widthPx));
      case "play":
        return togglePlay();
    }
  };

  const typing = (target: EventTarget) => target instanceof HTMLInputElement && target.type === "text";
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    modal.onKeyDown(e);
    if (e.defaultPrevented || typing(e.target)) return;
    if (e.target instanceof HTMLInputElement && e.target.type === "range" && isArrow(e.key)) return;
    if (e.key === " ") {
      e.preventDefault();
      if (!e.repeat && !panKey.current) {
        panKey.current = true;
        panned.current = false;
      }
      return;
    }
    const command = keyCommand(e);
    if (!command) return;
    e.preventDefault();
    run(command);
  };
  const onKeyUp = (e: KeyboardEvent<HTMLDivElement>) => {
    modal.onKeyUp(e);
    if (e.key !== " " || typing(e.target)) return;
    e.preventDefault();
    const wasPan = panned.current;
    panKey.current = false;
    panned.current = false;
    if (!wasPan) togglePlay();
  };

  const shown = (field: Field) => drafts[field] ?? clock(field === "in" ? range.startMs : field === "out" ? range.endMs : range.endMs - range.startMs, 3, hours);
  const commit = (field: Field) => {
    const text = drafts[field];
    if (text === undefined) return;
    const ms = parseClock(text);
    if (ms === null) return setProblem({ kind: "format" });
    const next =
      field === "in" ? { ...range, startMs: ms } : field === "out" ? { ...range, endMs: ms } : { ...range, endMs: range.startMs + ms };
    const wrong = rangeProblem(next, media);
    if (wrong) return setProblem(wrong);
    changeRange(next);
    if (view) setView(reveal(view, media, field === "in" ? next.startMs : next.endMs));
  };

  const problemText = (() => {
    if (!problem) return null;
    switch (problem.kind) {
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

  const exportIt = async () => {
    if (starting || p.busy || problem || rangeProblem(range, media)) return;
    // the button is disabled while the burn runs, and a disabled button drops the focus out of the dialog and its keys
    root.current?.focus();
    setStarting(true);
    try {
      await p.onExport(range);
    } finally {
      setStarting(false);
    }
  };

  const look = p.look();
  const subtitleStyle = { "--rb-sub-size": `${Math.max(8, look.sizeRatio * pictureH)}px`, color: p.color } as CSSProperties;
  const length = range.endMs - range.startMs;
  const estimate = sizeBytes && p.durationMs > 0 ? sizeText((sizeBytes * length) / p.durationMs, t) : null;

  const field = (name: Field, label: string, set?: { edge: "in" | "out"; label: string }) => (
    <div className="rb-field">
      <label htmlFor={`rb-${name}`}>{label}</label>
      <input
        id={`rb-${name}`}
        type="text"
        inputMode="decimal"
        spellCheck={false}
        data-testid={`rb-${name}`}
        className="num"
        value={shown(name)}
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
      {set && (
        <button type="button" className="ghost" data-testid={`rb-set-${set.edge}`} title={set.label} aria-label={set.label} onClick={() => run({ kind: "mark", edge: set.edge })}>
          <Crosshair className="icon" aria-hidden />
          {t("rangeBurn.setHere")}
        </button>
      )}
    </div>
  );

  return (
    <div className="modal rb-modal" role="dialog" aria-modal="true" aria-label={t("rangeBurn.title")} data-testid="range-burn" ref={root} tabIndex={-1} onKeyDown={onKeyDown} onKeyUp={onKeyUp}>
      <div className="modal-card rb-card">
        <div className="overlay-head">
          <Film className="icon" aria-hidden />
          <h2>{t("rangeBurn.title")}</h2>
          <button type="button" className="ghost icon-button" ref={close} aria-label={t("common.close")} data-testid="rb-close" onClick={p.onClose}>
            <X className="icon" aria-hidden />
          </button>
        </div>
        <p className="rb-hint">{t("rangeBurn.hint")}</p>

        <div className="rb-preview" style={{ aspectRatio: shape }}>
          <video
            ref={video}
            src={p.src}
            data-testid="rb-video"
            preload="auto"
            onLoadedMetadata={(e) => {
              if (e.currentTarget.currentTime === 0) e.currentTarget.currentTime = playheadMs / 1000;
            }}
            onClick={togglePlay}
            onPause={() => setPlaying("no")}
            onSeeked={(e) => playing === "no" && setPlayheadMs(e.currentTarget.currentTime * 1000)}
          />
          <div className="rb-subtitle" data-testid="rb-subtitle" style={subtitleStyle}>
            <SubtitleLines cue={cue} screen={screen} mode={p.mode} zhFirst={p.zhFirst} lang={p.lang} failed={cue && p.failed.get(cue.id)} />
          </div>
        </div>

        <div className="rb-transport">
          <button type="button" className="ghost icon-button" data-testid="rb-play" aria-label={t(playing === "no" ? "rangeBurn.play" : "rangeBurn.pause")} title={t(playing === "no" ? "rangeBurn.play" : "rangeBurn.pause")} onClick={togglePlay}>
            {playing === "no" ? <Play className="icon" aria-hidden /> : <Pause className="icon" aria-hidden />}
          </button>
          <button type="button" className="ghost" data-testid="rb-play-range" onClick={() => play("range")}>
            <Play className="icon" aria-hidden />
            {t("rangeBurn.playRange")}
          </button>
          <label className="rb-check">
            <input type="checkbox" data-testid="rb-loop" checked={loop} onChange={(e) => setLoop(e.target.checked)} />
            <Repeat className="icon" aria-hidden />
            {t("rangeBurn.loop")}
          </label>
          <span className="rb-clock num" data-testid="rb-clock">
            {clock(playheadMs, 3, hours)} / {clock(p.durationMs, 3, hours)}
          </span>
        </div>

        {view && (
          <div className="rb-zoombar">
            <button type="button" className="ghost icon-button" data-testid="rb-zoom-out" aria-label={t("rangeBurn.zoomOut")} title={t("rangeBurn.zoomOut")} onClick={() => run({ kind: "zoom", dir: -1 })}>
              <ZoomOut className="icon" aria-hidden />
            </button>
            <input
              type="range"
              className="rb-zoom"
              data-testid="rb-zoom"
              aria-label={t("rangeBurn.zoom")}
              min={0}
              max={1000}
              value={Math.round(zoomShare(view, media) * 1000)}
              onChange={(e) => setView(zoomFromShare(view, media, Number(e.target.value) / 1000))}
            />
            <button type="button" className="ghost icon-button" data-testid="rb-zoom-in" aria-label={t("rangeBurn.zoomIn")} title={t("rangeBurn.zoomIn")} onClick={() => run({ kind: "zoom", dir: 1 })}>
              <ZoomIn className="icon" aria-hidden />
            </button>
            <button type="button" className="ghost" data-testid="rb-zoom-range" onClick={() => setView(zoomToRange(view, media, range))}>
              {t("rangeBurn.zoomRange")}
            </button>
            <button type="button" className="ghost" data-testid="rb-fit" onClick={() => run({ kind: "fit" })}>
              <Maximize2 className="icon" aria-hidden />
              {t("rangeBurn.fit")}
            </button>
            <button type="button" className="ghost rb-snap" data-testid="rb-snap" aria-pressed={snap} title={t("rangeBurn.snapHint")} onClick={() => setSnap((s) => !s)}>
              <Magnet className="icon" aria-hidden />
              {t("rangeBurn.snap")}
            </button>
          </div>
        )}
        <Timeline
          media={media}
          view={view ?? fitView(media, 1)}
          range={range}
          cues={p.cues}
          offsetMs={p.offsetMs}
          playheadMs={playheadMs}
          guideMs={guideMs}
          snap={snap}
          panKey={panKey}
          onWidth={onWidth}
          onChange={onTimeline}
        />
        {view && <Overview media={media} view={view} range={range} playheadMs={playheadMs} onView={setView} />}
        <div className="rb-said" aria-live="polite" data-testid="rb-said">
          {said}
        </div>

        <div className="rb-fields">
          {field("in", t("rangeBurn.start"), { edge: "in", label: t("rangeBurn.setStartLabel") })}
          {field("out", t("rangeBurn.end"), { edge: "out", label: t("rangeBurn.setEndLabel") })}
          {field("length", t("rangeBurn.length"))}
        </div>
        <p className="rb-note" id="rb-note" data-testid="rb-note" role={problemText ? "alert" : undefined} data-error={problemText !== null}>
          {problemText ?? (estimate ? t("rangeBurn.estimate", { length: clock(length, 3, hours), size: estimate }) : clock(length, 3, hours))}
        </p>

        <details className="rb-keys">
          <summary>{t("rangeBurn.keys")}</summary>
          <dl>
            {RANGE_KEYS.map((row) => (
              <div key={row.keys}>
                <dt>
                  <kbd>{row.keys}</kbd>
                </dt>
                <dd>{t(row.what)}</dd>
              </div>
            ))}
          </dl>
          <ul>
            {RANGE_MOUSE.map((key) => (
              <li key={key}>{t(key)}</li>
            ))}
          </ul>
        </details>

        <div className="rb-footer">
          <div className="rb-status">
            {p.status}
          </div>
          <button
            type="button"
            className="primary"
            data-testid="rb-export"
            disabled={p.busy || starting || problem !== null}
            aria-describedby={problemText ? "rb-note" : undefined}
            onClick={() => void exportIt()}
          >
            <Film className="icon" aria-hidden />
            {t("rangeBurn.export")}
          </button>
        </div>
      </div>
    </div>
  );
}
