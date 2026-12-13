import { type KeyboardEvent, type PointerEvent, type RefObject, useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { useT } from "../i18n/I18nProvider";
import type { Cue } from "../player/cues";
import { edgeStep } from "./keys";
import {
  type Drag,
  type Media,
  type TimeRange,
  type View,
  beginDrag,
  centreOn,
  clock,
  dragTo,
  firstEndingAfter,
  hitTest,
  isClick,
  msAt,
  panBy,
  pxAt,
  setEdge,
  snapTargets,
  ticks,
  visibleMs,
  zoomBy,
} from "./timeline";

export const RULER_PX = 26;
export const TRACK_PX = 52;
const WHEEL_ZOOM = 0.0018;
/** A drag this close to either side scrolls the timeline, faster the farther out the pointer is. */
const EDGE_SCROLL_PX = 24;

/** What a drag, a wheel turn or a key on an edge changed. A field left out stays as it was. */
export interface TimelineChange {
  readonly range?: TimeRange;
  readonly view?: View;
  readonly playheadMs?: number;
  readonly guideMs?: number | null;
  /** An edge moved by a key, which is announced. */
  readonly nudged?: "in" | "out";
}

interface Props {
  readonly media: Media;
  readonly view: View;
  readonly range: TimeRange;
  readonly cues: readonly Cue[];
  readonly offsetMs: number;
  readonly playheadMs: number;
  readonly guideMs: number | null;
  readonly snap: boolean;
  /** True while Space is held, which makes a left drag scroll. */
  readonly panKey: RefObject<boolean>;
  readonly onWidth: (px: number) => void;
  readonly onChange: (change: TimelineChange) => void;
}

/** The colours of the design tokens in `styles.css`, which a canvas cannot read as variables. */
const INK = {
  ruler: "#121215",
  track: "#0b0b0d",
  tick: "rgb(255 255 255 / 0.22)",
  tickMajor: "rgb(255 255 255 / 0.45)",
  label: "#a3a3ab",
  cue: "#2c2c33",
  cueEdge: "rgb(255 255 255 / 0.16)",
  cueIn: "#5a4a26",
  cueText: "#d4d4d8",
  outside: "rgb(0 0 0 / 0.45)",
  range: "rgb(240 178 62 / 0.14)",
  accent: "#f0b23e",
  playhead: "#ff6b6b",
  guide: "#5ad19a",
};

function draw(canvas: HTMLCanvasElement, p: Props) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const { view, media, range, cues, offsetMs } = p;
  const dpr = window.devicePixelRatio || 1;
  const height = RULER_PX + TRACK_PX;
  if (canvas.width !== Math.round(view.widthPx * dpr) || canvas.height !== Math.round(height * dpr)) {
    canvas.width = Math.round(view.widthPx * dpr);
    canvas.height = Math.round(height * dpr);
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = INK.ruler;
  ctx.fillRect(0, 0, view.widthPx, RULER_PX);
  ctx.fillStyle = INK.track;
  ctx.fillRect(0, RULER_PX, view.widthPx, TRACK_PX);

  const marks = ticks(view, media);
  const hours = media.durationMs >= 3_600_000;
  ctx.fillStyle = INK.tick;
  for (const ms of marks.minor) ctx.fillRect(Math.round(pxAt(view, ms)), RULER_PX - 6, 1, 6);
  ctx.fillStyle = INK.tickMajor;
  ctx.font = "11px Inter, 'Segoe UI', system-ui, sans-serif";
  ctx.textBaseline = "top";
  for (const ms of marks.major) {
    const x = Math.round(pxAt(view, ms));
    ctx.fillRect(x, RULER_PX - 12, 1, 12);
    ctx.fillStyle = INK.label;
    ctx.fillText(clock(ms, marks.decimals, hours), x + 4, 4);
    ctx.fillStyle = INK.tickMajor;
  }

  const rightMs = view.leftMs + visibleMs(view);
  const top = RULER_PX + 10;
  const blockH = TRACK_PX - 20;
  ctx.font = "11.5px Inter, 'Segoe UI', 'Microsoft JhengHei UI', system-ui, sans-serif";
  ctx.textBaseline = "middle";
  for (let i = firstEndingAfter(cues, view.leftMs - offsetMs); i < cues.length; i++) {
    const cue = cues[i];
    if (!cue || cue.startMs + offsetMs > rightMs) break;
    const x = pxAt(view, cue.startMs + offsetMs);
    const w = Math.max(1, pxAt(view, cue.endMs + offsetMs) - x);
    const inside = cue.endMs + offsetMs > range.startMs && cue.startMs + offsetMs < range.endMs;
    ctx.fillStyle = inside ? INK.cueIn : INK.cue;
    ctx.fillRect(x, top, w, blockH);
    if (w >= 4) {
      ctx.fillStyle = INK.cueEdge;
      ctx.fillRect(x, top, 1, blockH);
    }
    if (w >= 36) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(x + 4, top, w - 8, blockH);
      ctx.clip();
      ctx.fillStyle = INK.cueText;
      ctx.fillText((cue.zh || cue.src).replace(/\s+/g, " "), x + 5, top + blockH / 2);
      ctx.restore();
    }
  }

  const inPx = pxAt(view, range.startMs);
  const outPx = pxAt(view, range.endMs);
  ctx.fillStyle = INK.outside;
  if (inPx > 0) ctx.fillRect(0, RULER_PX, Math.min(inPx, view.widthPx), TRACK_PX);
  if (outPx < view.widthPx) ctx.fillRect(Math.max(0, outPx), RULER_PX, view.widthPx - Math.max(0, outPx), TRACK_PX);
  ctx.fillStyle = INK.range;
  ctx.fillRect(inPx, 0, outPx - inPx, height);
  ctx.fillStyle = INK.accent;
  ctx.fillRect(inPx, RULER_PX - 3, outPx - inPx, 3);
  ctx.fillRect(Math.round(inPx) - 1, 0, 2, height);
  ctx.fillRect(Math.round(outPx) - 1, 0, 2, height);

  if (p.guideMs !== null) {
    // over the range edge it snapped, so it shows as a green edge with a marker on the ruler
    const x = Math.round(pxAt(view, p.guideMs));
    ctx.fillStyle = INK.guide;
    ctx.fillRect(x - 1, 0, 2, height);
    ctx.beginPath();
    ctx.moveTo(x - 6, RULER_PX - 1);
    ctx.lineTo(x, RULER_PX - 8);
    ctx.lineTo(x + 6, RULER_PX - 1);
    ctx.closePath();
    ctx.fill();
  }

  const head = Math.round(pxAt(view, p.playheadMs));
  if (head >= -6 && head <= view.widthPx + 6) {
    ctx.fillStyle = INK.playhead;
    ctx.fillRect(head, 0, 1, height);
    ctx.beginPath();
    ctx.moveTo(head - 5, 0);
    ctx.lineTo(head + 6, 0);
    ctx.lineTo(head + 0.5, 7);
    ctx.closePath();
    ctx.fill();
  }
}

/**
 * The ruler and the subtitle track of the range picker, drawn on a canvas so a long video with
 * thousands of cues stays smooth: only the cues on screen are drawn. The two range edges are
 * focusable sliders over it. Every drag goes through `dragTo` in `timeline.ts`.
 */
export function Timeline(p: Props) {
  const { t } = useT();
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const drag = useRef<Drag | null>(null);
  const pointer = useRef({ x: 0, alt: false });
  const latest = useRef(p);
  latest.current = p;
  const targets = useMemo(() => snapTargets(p.cues, p.offsetMs, p.media), [p.cues, p.offsetMs, p.media]);

  useLayoutEffect(() => {
    if (canvas.current) draw(canvas.current, p);
  });

  const { onWidth } = p;
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const seen = new ResizeObserver(() => onWidth(el.clientWidth));
    seen.observe(el);
    onWidth(el.clientWidth);
    return () => seen.disconnect();
  }, [onWidth]);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const now = latest.current;
      const x = e.clientX - el.getBoundingClientRect().left;
      if (e.ctrlKey || e.metaKey) {
        now.onChange({ view: zoomBy(now.view, now.media, Math.exp(-e.deltaY * WHEEL_ZOOM), x) });
        return;
      }
      const dx = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      now.onChange({ view: panBy(now.view, now.media, dx) });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const pointAt = (e: PointerEvent) => {
    const rect = box.current?.getBoundingClientRect();
    return { x: e.clientX - (rect?.left ?? 0), y: e.clientY - (rect?.top ?? 0) };
  };

  const apply = (x: number, alt: boolean, view: View) => {
    const current = drag.current;
    if (!current) return;
    const now = latest.current;
    const out = dragTo(current, x, { range: now.range, view, media: now.media, targets: now.snap && !alt ? targets : null, playheadMs: now.playheadMs });
    now.onChange({ range: out.range, view: out.view, guideMs: out.guideMs, ...(out.playheadMs === null ? {} : { playheadMs: out.playheadMs }) });
  };
  const step = (e: PointerEvent, x: number) => {
    pointer.current = { x, alt: e.altKey };
    apply(x, e.altKey, p.view);
  };

  // An edge, the range or a new range dragged against either side keeps going: the timeline scrolls under it.
  useEffect(() => {
    let handle = 0;
    const tick = () => {
      const kind = drag.current?.kind;
      const { x, alt } = pointer.current;
      const now = latest.current;
      const over = x < EDGE_SCROLL_PX ? x - EDGE_SCROLL_PX : x > now.view.widthPx - EDGE_SCROLL_PX ? x - now.view.widthPx + EDGE_SCROLL_PX : 0;
      if (over !== 0 && (kind === "in" || kind === "out" || kind === "move" || kind === "create")) {
        const view = panBy(now.view, now.media, Math.max(-40, Math.min(40, over * 0.5)));
        if (view.leftMs !== now.view.leftMs) apply(x, alt, view);
      }
      handle = requestAnimationFrame(tick);
    };
    handle = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(handle);
  });

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0 && e.button !== 1) return;
    e.preventDefault();
    const { x, y } = pointAt(e);
    const hit = hitTest(p.view, p.range, x, y < RULER_PX);
    drag.current = beginDrag(hit, p.view, p.range, x, e.button === 1 || p.panKey.current === true);
    e.currentTarget.setPointerCapture(e.pointerId);
    if (hit === "in" || hit === "out") box.current?.querySelector<HTMLElement>(`[data-edge="${hit}"]`)?.focus();
    step(e, x);
  };

  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (!current) return;
    drag.current = null;
    const { x } = pointAt(e);
    p.onChange({ guideMs: null, ...(isClick(current, x) ? { playheadMs: Math.min(Math.max(msAt(p.view, x), 0), p.media.durationMs) } : {}) });
  };

  const onEdgeKey = (edge: "in" | "out") => (e: KeyboardEvent) => {
    const delta = edgeStep(e, p.media.frameMs);
    if (delta === null) return;
    e.preventDefault();
    e.stopPropagation();
    const range = setEdge(p.range, edge, (edge === "in" ? p.range.startMs : p.range.endMs) + delta, p.media);
    const at = edge === "in" ? range.startMs : range.endMs;
    const shown = at < p.view.leftMs || at > p.view.leftMs + visibleMs(p.view);
    p.onChange({ range, nudged: edge, ...(shown ? { view: centreOn(p.view, p.media, at) } : {}) });
  };

  const hours = p.media.durationMs >= 3_600_000;
  const edge = (which: "in" | "out") => {
    const ms = which === "in" ? p.range.startMs : p.range.endMs;
    const x = pxAt(p.view, ms);
    return (
      <div
        role="slider"
        tabIndex={0}
        data-edge={which}
        data-testid={`rb-handle-${which}`}
        className="rb-handle"
        data-hidden={x < -8 || x > p.view.widthPx + 8}
        style={{ left: `${x}px` }}
        aria-label={t(which === "in" ? "rangeBurn.handleIn" : "rangeBurn.handleOut")}
        aria-valuemin={0}
        aria-valuemax={Math.round(p.media.durationMs)}
        aria-valuenow={Math.round(ms)}
        aria-valuetext={clock(ms, 3, hours)}
        onKeyDown={onEdgeKey(which)}
      />
    );
  };

  return (
    <div
      ref={box}
      className="rb-timeline"
      data-testid="rb-timeline"
      role="group"
      aria-label={t("rangeBurn.timeline")}
      data-px-per-sec={p.view.pxPerSec}
      data-left-ms={p.view.leftMs}
      data-guide-ms={p.guideMs ?? undefined}
      style={{ height: RULER_PX + TRACK_PX }}
      onPointerDown={onPointerDown}
      onPointerMove={(e) => step(e, pointAt(e).x)}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onAuxClick={(e) => e.preventDefault()}
    >
      <canvas ref={canvas} className="rb-canvas" style={{ width: p.view.widthPx, height: RULER_PX + TRACK_PX }} aria-hidden />
      {edge("in")}
      {edge("out")}
    </div>
  );
}

/** The whole video as a thin strip: the range, and the window the timeline shows, which a drag moves. */
export function Overview({ media, view, range, playheadMs, onView }: { media: Media; view: View; range: TimeRange; playheadMs: number; onView: (v: View) => void }) {
  const { t } = useT();
  const share = (ms: number) => `${(ms / Math.max(media.durationMs, 1)) * 100}%`;
  const follow = (e: PointerEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    onView(centreOn(view, media, ((e.clientX - rect.left) / Math.max(rect.width, 1)) * media.durationMs));
  };
  return (
    <div
      className="rb-overview"
      data-testid="rb-overview"
      role="presentation"
      aria-label={t("rangeBurn.overview")}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        follow(e);
      }}
      onPointerMove={(e) => e.buttons & 1 && follow(e)}
    >
      <span className="rb-overview-range" style={{ left: share(range.startMs), width: share(range.endMs - range.startMs) }} />
      <span className="rb-overview-window" data-testid="rb-overview-window" style={{ left: share(view.leftMs), width: share(visibleMs(view)) }} />
      <span className="rb-overview-head" style={{ left: share(playheadMs) }} />
    </div>
  );
}
