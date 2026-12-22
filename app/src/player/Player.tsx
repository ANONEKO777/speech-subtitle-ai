import { convertFileSrc } from "@tauri-apps/api/core";
import { type CSSProperties, type ComponentProps, type ReactNode, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { openFolder, pickFolder } from "../api/backend";
import type { Backend, CueFailures, LanguageInfo } from "../api/client";
import { MIXED, type ProjectSource, sourceHtmlLang } from "../api/sourceLang";
import { SpokenLang } from "./spokenLang";
import type { Target } from "../api/targets";
import { type Look, type Playback, fetchFrameRate, takeStill } from "../api/library";
import { type CueEditing, type Loaded, useCueEditing } from "../editor/useCueEditing";
import { active as retranslating } from "../editor/retranslate";
import { useRetranslate } from "../editor/useRetranslate";
import { exportItems } from "../export/exports";
import { useT } from "../i18n/I18nProvider";
import type { Settings } from "../settings/settings";
import { useSummary } from "../summary/useSummary";
import { Controls } from "./Controls";
import { BurnCard, HelpOverlay, Toast } from "./Overlays";
import { SidePanel, type Tab } from "./SidePanel";
import type { Cue } from "./cues";
import { openFailures } from "./failures";
import { SubtitleLines } from "./SubtitleLines";
import { languageName } from "../i18n/languageName";
import { type Action, isArrow, keyAction } from "./shortcuts";
import { adjacentCue, clampOffset, playClock, startOnVideo } from "./transport";
import { useActiveCue } from "./useActiveCue";
import { CLIP_S, clipSpan } from "./clip";
import { useBurn } from "./useBurn";
import { RangeBurnDialog } from "../rangeburn/RangeBurnDialog";
import { RedoRangeDialog } from "../redorange/RedoRangeDialog";
import type { TimeRange } from "../rangeburn/timeline";
import { useIdle } from "./useIdle";
import { useOffset } from "./useOffset";
import { useToast } from "./useToast";
import { useTransport } from "./useTransport";
import { type Said, plainText, said, word } from "../i18n/notice";

interface Props {
  readonly backend: Backend;
  readonly projectId: string;
  readonly videoPath: string;
  /** The language spoken in the video. */
  readonly source: ProjectSource;
  readonly settings: Settings;
  readonly onSettings: (patch: Partial<Settings>) => void;
  readonly languages: readonly LanguageInfo[];
  readonly lang: string;
  readonly onLang: (code: string) => void;
  /** The languages of `languages` the backend has not judged. */
  readonly experimental: ReadonlySet<string>;
  /** The languages the video can still be translated into, and what picking one does. */
  readonly addable: readonly Target[];
  readonly onAddTarget: (code: string) => void;
  readonly addBlocked: string | null;
  /** The side tab the player opens on. */
  readonly openTab: Tab;
  readonly onMakeSummary: () => void;
  readonly summaryBlocked: string | null;
  /** The cues of `lang` that the translator could not do. */
  readonly failures: CueFailures | undefined;
  readonly loaded: Loaded;
  /** What the last run did with the person's edits, shown until something else happens. */
  readonly notice: string | null;
  /** Where the project was left and its subtitle offset. */
  readonly playback: Playback;
  readonly hasPrevVideo: boolean;
  readonly hasNextVideo: boolean;
  /** Plays the previous (-1) or next (1) video of the play queue. */
  readonly onStep: (dir: 1 | -1) => void;
  /** Why the cues cannot be changed now, or null. */
  readonly locked?: string | null;
  /** A change of the cues was saved. */
  readonly onSaved?: () => void;
  /** Passed to the side column. */
  readonly notices?: ReactNode;
  readonly langTools?: ReactNode;
  /** Passed to the side column. */
  readonly terms?: ComponentProps<typeof SidePanel>["terms"];
  /** The library tab of the side column. */
  readonly library: ReactNode;
  /** The queue tab of the side column, and the text on its tab. */
  readonly batch: ReactNode;
  readonly batchBadge: string | null;
  /** Counts up each time something outside asks to show the queue tab. */
  readonly batchRequest: number;
  /** Recognizing a part of the video again: why it cannot start now, and what follows a change of the subtitles on disk. */
  readonly redoRange?: { readonly blocked: string | null; readonly onChanged: () => void };
}

function extension(path: string): string {
  return path.slice(path.lastIndexOf(".") + 1).toLowerCase();
}

/** A seek lands on the frame at or before the target. Aiming a few frames into the cue makes that frame belong to the cue, so its subtitle shows. */
const SEEK_NUDGE_MS = 50;
const IDLE_MS = 2500;

/** True when the key should go to the focused control, not the player. */
function ownsKey(target: EventTarget | null, key: string): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || /^(TEXTAREA|SELECT)$/.test(target.tagName)) return true;
  if (target instanceof HTMLInputElement) return target.type === "range" ? isArrow(key) : true;
  return false;
}

export function Player(props: Props) {
  const { t: translate, locale } = useT();
  const { backend, projectId, videoPath, source, settings, onSettings, languages, lang, onLang, loaded, notice, playback } = props;
  const video = useRef<HTMLVideoElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const [mediaFailed, setMediaFailed] = useState(false);
  const [soundOnly, setSoundOnly] = useState(false);
  const [noPicture, setNoPicture] = useState(false);
  const unplayable = mediaFailed || noPicture;
  useLayoutEffect(() => {
    setMediaFailed(false);
    setSoundOnly(false);
    setNoPicture(false);
  }, [videoPath]);
  // the web view plays the sound of a file whose picture it cannot decode, with no error
  useEffect(() => {
    if (!soundOnly) return;
    let current = true;
    fetchFrameRate(backend, projectId).then(
      (pictureRate) => current && pictureRate !== null && setNoPicture(true),
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [soundOnly, backend, projectId]);
  const [tab, setTab] = useState<Tab>(props.openTab);
  const seenBatchRequest = useRef(props.batchRequest);
  useEffect(() => {
    if (props.batchRequest !== seenBatchRequest.current) {
      seenBatchRequest.current = props.batchRequest;
      setTab("queue");
    }
  }, [props.batchRequest]);
  const [status, setStatus] = useState<string | null>(notice);
  const [helpOpen, setHelpOpen] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [osd, setOsd] = useState<string | null>(null);
  const osdTimer = useRef(0);
  const { toast, show: showToast, hide: hideToast } = useToast();

  const own = useCueEditing(backend, projectId, lang, loaded, props.onSaved);
  const again = useRetranslate(backend, projectId, lang, own.adopt, setStatus);
  const locked = props.locked ?? null;
  const busy = locked ?? (retranslating(again.run) ? translate("retranslate.busy") : null);
  const editing = useMemo<CueEditing>(() => {
    if (busy === null) return own;
    const refuse = () => setStatus(busy);
    return { ...own, state: { ...own.state, undo: [] }, editingId: null, begin: refuse, undo: async () => refuse() };
  }, [own, busy]);
  const summary = useSummary(backend, projectId, lang, loaded);
  const cues = editing.state.cues;
  const { offsetMs, change: changeOffset } = useOffset(backend, projectId, playback.offsetMs);
  const { cue: active, screen } = useActiveCue(video, cues, offsetMs);
  const cue = active >= 0 ? cues[active] : undefined;
  const failed = useMemo(() => openFailures(props.failures, cues, editing.state.edited), [props.failures, cues, editing.state.edited]);

  const say = useCallback((text: string | void) => {
    if (!text) return;
    window.clearTimeout(osdTimer.current);
    setOsd(text);
    osdTimer.current = window.setTimeout(() => setOsd(null), 1100);
  }, []);

  const t = useTransport(video, {
    backend,
    projectId,
    savedPosition: playback.positionS,
    onResumed: (at) =>
      showToast({ text: translate("player.resumed", { time: playClock(at) }), action: { label: translate("player.restart"), run: () => video.current && (video.current.currentTime = 0) } }),
    onEnded: () => {
      if (props.hasNextVideo) props.onStep(1);
    },
  });
  // the web view may guess a length for a file it cannot decode: 292 s for a .ts of 15 s
  const durationS = mediaFailed ? 0 : t.duration;

  // a message about the lines of one language, such as "press Ctrl+Z", does not follow the switch to another
  useEffect(() => {
    setStatus(notice);
  }, [notice, lang]);
  // nor does it outlive an undo of the change it was about
  const depth = own.state.undo.length;
  const deepest = useRef(depth);
  useEffect(() => {
    if (depth < deepest.current) setStatus(notice);
    deepest.current = depth;
  }, [depth, notice]);
  useEffect(() => () => window.clearTimeout(osdTimer.current), []);

  const undo = editing.undo;
  const shownLanguage = languages.find((l) => l.code === lang);
  const label = shownLanguage ? languageName(locale, shownLanguage) : lang;

  const look = useCallback((): Look => {
    const v = video.current;
    const box = v?.clientHeight ?? 0;
    const picture = v && v.videoWidth > 0 ? Math.min(box, (v.clientWidth * v.videoHeight) / v.videoWidth) : box;
    return {
      mode: settings.mode,
      zhFirst: settings.zhFirst,
      sizeRatio: picture > 0 ? Math.min(0.2, Math.max(0.01, settings.fontSize / picture)) : 0.045,
      color: settings.color,
    };
  }, [settings.mode, settings.zhFirst, settings.fontSize, settings.color]);

  const fail = useCallback(
    (what: (reason: string) => string, reason: Said, burn = false) => showToast({ text: what(word(reason, locale)), error: true, burn }),
    [showToast, locale],
  );

  const shoot = useCallback(
    async (burn: boolean) => {
      const v = video.current;
      if (!v) return;
      try {
        const still = await takeStill(backend, projectId, { timeS: v.currentTime, lang, burn, dir: settings.outputDir, look: look() });
        const copied = await navigator.clipboard
          .write([new ClipboardItem({ "image/png": still.png })])
          .then(() => true)
          .catch(() => false);
        showToast({
          text: translate(copied ? "player.shot.copied" : "player.shot.notCopied", { path: still.path }),
          action: {
            label: translate("player.openFolder"),
            run: () => void openFolder(still.path).catch((e: unknown) => fail((reason) => translate("player.err.openFolder", { reason }), said(e))),
          },
        });
      } catch (e) {
        fail((reason) => translate("player.err.shot", { reason }), said(e));
      }
    },
    [backend, projectId, lang, settings.outputDir, look, showToast, fail, translate],
  );

  const burn = useBurn(backend, (view) => {
    if (view.state === "done") {
      showToast({
        text: translate("player.burn.done", { path: view.output }),
        burn: true,
        action: {
          label: translate("player.openFolder"),
          run: () => void openFolder(view.output).catch((e: unknown) => fail((reason) => translate("player.err.openFolder", { reason }), said(e))),
        },
      });
    } else if (view.state === "failed") fail((reason) => translate("player.err.export", { reason }), view.error ?? plainText(""), true);
    else showToast({ text: translate("player.burn.cancelled"), burn: true });
  });
  const startBurn = (clip: boolean) => {
    const v = video.current;
    const span = clipSpan(v?.currentTime ?? 0, v && Number.isFinite(v.duration) ? v.duration : 0);
    void burn.start(projectId, { lang, dir: settings.outputDir, look: look(), startS: clip ? span.startS : 0, endS: clip ? span.endS : null });
  };
  const [rangeFrom, setRangeFrom] = useState<number | null>(null);
  const openRange = () => {
    const v = video.current;
    v?.pause();
    // a message of the player, such as where it resumed, is not for the picker, whose status area shows only the burn's
    if (!toast?.burn) hideToast();
    setRangeFrom((v?.currentTime ?? 0) * 1000);
  };
  const [redoAt, setRedoAt] = useState<{ readonly positionMs: number; readonly part: TimeRange | null } | null>(null);
  const openRedo = (part: TimeRange | null) => {
    const v = video.current;
    v?.pause();
    setRedoAt({ positionMs: (v?.currentTime ?? 0) * 1000, part });
  };
  const burnStatus = (
    <>
      <BurnCard view={burn.view} error={burn.error} onCancel={burn.cancel} />
      <Toast toast={toast} onClose={hideToast} />
    </>
  );

  const seekMs = useCallback((ms: number) => {
    if (video.current) video.current.currentTime = ms / 1000;
  }, []);
  const seekCue = useCallback(
    (c: Cue) => seekMs(Math.min(startOnVideo(c, offsetMs) + SEEK_NUDGE_MS, c.endMs + offsetMs - 1)),
    [seekMs, offsetMs],
  );
  const seekChapter = useCallback(
    (seconds: number) => {
      seekMs(seconds * 1000);
      setTab("cues");
    },
    [seekMs],
  );

  const jumpLine = (dir: 1 | -1) => {
    const now = (video.current?.currentTime ?? 0) * 1000;
    const i = adjacentCue(cues, offsetMs, now, dir);
    const target = i === null ? undefined : cues[i];
    if (!target) return say(dir > 0 ? translate("player.osd.noNext") : translate("player.osd.noPrev"));
    seekCue(target);
    say(translate("player.osd.line", { n: (i ?? 0) + 1 }));
  };

  const nudgeOffset = (delta: number) => {
    const next = clampOffset(offsetMs + delta);
    changeOffset(next);
    say(translate("player.osd.offset", { delta: `${next >= 0 ? "+" : "−"}${(Math.abs(next) / 1000).toFixed(1)}` }));
  };

  const togglePip = async () => {
    try {
      if (document.pictureInPictureElement) await document.exitPictureInPicture();
      else {
        await video.current?.requestPictureInPicture();
        showToast({ text: translate("player.pipNote") });
      }
    } catch (e) {
      fail((reason) => translate("player.err.pip", { reason }), said(e));
    }
  };

  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void stage.current?.requestFullscreen().catch((e: unknown) => fail((reason) => translate("player.err.fullscreen", { reason }), said(e)));
  };

  const run = (a: Action) => {
    switch (a.kind) {
      case "toggle-play":
        return t.togglePlay();
      case "seek":
        return say(t.seekBy(a.seconds));
      case "seek-percent":
        return say(t.seekPercent(a.percent));
      case "volume":
        return say(t.volumeBy(a.delta));
      case "mute":
        return say(t.toggleMute());
      case "fullscreen":
        return toggleFullscreen();
      case "screenshot":
        return void shoot(settings.burnShots !== a.invertBurn);
      case "speed":
        return say(t.speedStep(a.dir));
      case "frame":
        return say(t.frameStep(a.dir));
      case "line":
        return jumpLine(a.dir);
      case "loop":
        return say(t.cycleLoop());
      case "pip":
        return void togglePip();
      case "offset":
        return nudgeOffset(a.deltaMs);
      case "video":
        return props.onStep(a.dir);
      case "help":
        return setHelpOpen((v) => !v);
    }
  };
  const latest = useRef(run);
  latest.current = run;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "z" && !ownsKey(e.target, "z")) {
        e.preventDefault();
        void undo();
        return;
      }
      if (e.key === "Escape") {
        setHelpOpen(false);
        return;
      }
      if (e.repeat && !isArrow(e.key) && e.key !== "," && e.key !== ".") return;
      if (ownsKey(e.target, e.key)) return;
      const action = keyAction(e);
      if (!action) return;
      e.preventDefault();
      latest.current(action);
    };
    const swallowSpace = (e: KeyboardEvent) => {
      if (e.key === " " && !ownsKey(e.target, e.key)) e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", swallowSpace);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", swallowSpace);
    };
  }, [undo]);

  useEffect(() => {
    const onChange = () => setFullscreen(document.fullscreenElement === stage.current);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  const { idle, wake } = useIdle(stage, IDLE_MS);

  const spoken = useCallback((code: string) => sourceHtmlLang(code, source.keepScript), [source.keepScript]);

  const subtitleStyle = {
    "--sub-size": `${settings.fontSize}px`,
    "--sub-lh": settings.lineHeight,
    color: settings.color,
  } as CSSProperties;

  return (
    <SpokenLang.Provider value={spoken}>
    <div className="player">
      <div
        className="stage"
        ref={stage}
        data-testid="stage"
        data-fullscreen={fullscreen}
        data-overlay={settings.fsOverlay}
        data-idle={idle && !t.paused}
        onMouseMove={wake}
      >
        <div className="video-wrap">
          <video
            key={videoPath}
            ref={video}
            data-testid="video"
            src={convertFileSrc(videoPath)}
            onError={() => setMediaFailed(true)}
            onLoadedData={(e) => setSoundOnly(e.currentTarget.videoWidth === 0)}
            onClick={() => t.togglePlay()}
            onDoubleClick={toggleFullscreen}
            {...t.videoProps}
          />
          {osd && (
            <div className="osd" data-testid="osd" aria-live="polite">
              {osd}
            </div>
          )}
          {rangeFrom === null && burnStatus}
          <Controls
            paused={t.paused}
            time={t.time}
            duration={durationS}
            volume={t.volume}
            muted={t.muted}
            rate={t.rate}
            loop={t.loop}
            offsetMs={offsetMs}
            fullscreen={fullscreen}
            hasPrevVideo={props.hasPrevVideo}
            hasNextVideo={props.hasNextVideo}
            burnShots={settings.burnShots}
            fsOverlay={settings.fsOverlay}
            outputDir={settings.outputDir}
            onPlay={t.togglePlay}
            onSeek={t.seekTo}
            onVolume={t.setVolumeTo}
            onMute={() => say(t.toggleMute())}
            onRate={(r) => say(t.setRateTo(r))}
            onLoop={() => say(t.cycleLoop())}
            onLine={jumpLine}
            onVideo={props.onStep}
            onOffset={(ms) => changeOffset(ms)}
            onShot={() => void shoot(settings.burnShots)}
            onPip={() => void togglePip()}
            onFullscreen={toggleFullscreen}
            onBurnShots={(burnShots) => onSettings({ burnShots })}
            onFsOverlay={(fsOverlay) => onSettings({ fsOverlay })}
            onPickFolder={() =>
              void pickFolder().then(
                (dir) => dir && onSettings({ outputDir: dir }),
                (e: unknown) => fail((reason) => translate("player.err.pickFolder", { reason }), said(e)),
              )
            }
            onHelp={() => setHelpOpen(true)}
          />
          {helpOpen && <HelpOverlay onClose={() => setHelpOpen(false)} />}
        </div>
        {unplayable && (
          <div className="notice" role="alert" data-testid="unplayable">
            {translate("player.unplayable", { ext: extension(videoPath).toUpperCase() })}
          </div>
        )}
        <div className="subtitle" data-testid="subtitle" style={subtitleStyle}>
          <SubtitleLines cue={cue} screen={screen} mode={settings.mode} zhFirst={settings.zhFirst} lang={lang} failed={cue && failed.get(cue.id)} />
        </div>
      </div>
      <SidePanel
        backend={backend}
        projectId={projectId}
        tab={tab}
        onTab={setTab}
        editing={editing}
        active={active}
        mode={settings.mode}
        marks={source.lang === MIXED}
        spokenIn={source.lang}
        languages={languages}
        lang={lang}
        onLang={onLang}
        experimental={props.experimental}
        addable={props.addable}
        onAddTarget={props.onAddTarget}
        addBlocked={props.addBlocked}
        onMakeSummary={props.onMakeSummary}
        summaryBlocked={props.summaryBlocked}
        failed={failed}
        retranslate={{ run: again.run, blocked: locked, onLines: again.start, onCancel: again.cancel }}
        summary={summary?.text}
        summaryDegraded={summary?.degraded ?? false}
        summaryFailed={summary?.failed ?? false}
        exports={exportItems(videoPath, lang, label, source.lang)}
        actions={[
          { id: "burn-full", label: translate("player.burn.full"), run: () => startBurn(false), disabled: burn.view?.state === "running" },
          { id: "burn-clip", label: translate("player.burn.clip", { seconds: CLIP_S }), run: () => startBurn(true), disabled: burn.view?.state === "running" },
          { id: "burn-range", label: translate("rangeBurn.menu"), run: openRange, disabled: !(durationS > 0) },
        ]}
        redo={props.redoRange && { blocked: props.redoRange.blocked, durationMs: durationS * 1000, onOpen: openRedo }}
        status={status ?? locked}
        onStatus={setStatus}
        notices={props.notices}
        langTools={props.langTools}
        terms={props.terms}
        onSeekCue={seekCue}
        onSeekSeconds={seekChapter}
        library={props.library}
        batch={props.batch}
        batchBadge={props.batchBadge}
      />
      {rangeFrom !== null && (
        <RangeBurnDialog
          backend={backend}
          projectId={projectId}
          src={convertFileSrc(videoPath)}
          durationMs={durationS * 1000}
          positionMs={rangeFrom}
          cues={cues}
          offsetMs={offsetMs}
          lang={lang}
          mode={settings.mode}
          zhFirst={settings.zhFirst}
          color={settings.color}
          failed={failed}
          look={look}
          busy={burn.view?.state === "running"}
          status={burnStatus}
          onExport={(range) => burn.start(projectId, { lang, dir: settings.outputDir, look: look(), startS: range.startMs / 1000, endS: range.endMs / 1000 })}
          onClose={() => setRangeFrom(null)}
        />
      )}
      {redoAt !== null && props.redoRange && durationS > 0 && (
        <RedoRangeDialog
          backend={backend}
          projectId={projectId}
          src={convertFileSrc(videoPath)}
          durationMs={durationS * 1000}
          positionMs={redoAt.positionMs}
          initialRange={redoAt.part ?? undefined}
          cues={cues}
          blocked={props.redoRange.blocked}
          summaryBlocked={props.summaryBlocked}
          onChanged={props.redoRange.onChanged}
          onMakeSummary={props.onMakeSummary}
          onClose={() => setRedoAt(null)}
        />
      )}
    </div>
    </SpokenLang.Provider>
  );
}
