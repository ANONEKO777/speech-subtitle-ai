import { AudioLines, Captions, Cpu, Film, Home, Layers, ListPlus, LoaderCircle, Settings, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { isDetection, preselect } from "./api/detect";
import { planImport } from "./api/importPlan";
import { DEFAULT_SOURCE, type ProjectSource, type SourceLang, pickedSource, sourceLabel, usableSource } from "./api/sourceLang";
import { isExperimentalTarget, targetFor, targetLanguage, targetsOf } from "./api/targets";
import { type BackendStatus, allowVideo, watchBackend } from "./api/backend";
import {
  type Backend,
  type CueFailures,
  type LanguageInfo,
  type LanguageSet,
  type ProjectView,
  cancelJob,
  createProject,
  fetchCues,
  fetchEditedIds,
  fetchLanguageSet,
  fetchLanguages,
  fetchProject,
  startJob,
  startSummary,
} from "./api/client";
import { AddDialog, rowsFor } from "./batch/AddDialog";
import { type AddEntry, cancelPower } from "./batch/api";
import { BatchPanel } from "./batch/BatchPanel";
import { CountdownModal } from "./batch/CountdownModal";
import { type BatchItem, formatEta, overall } from "./batch/model";
import { notifyWindows } from "./batch/notify";
import { classifyPath } from "./batch/paths";
import { useBatch } from "./batch/useBatch";
import { type LibraryItem, NO_PLAYBACK, NO_PROJECTS, type Playback, type Projects, type UnfinishedItem, fetchLibrary, fetchPlayback, putPlayback } from "./api/library";
import type { Backup } from "./api/rerun";
import type { Loaded } from "./editor/useCueEditing";
import type { Translate } from "./i18n";
import { type Explained, explain } from "./i18n/explain";
import { useT } from "./i18n/I18nProvider";
import { type Said, said, word } from "./i18n/notice";
import { languageName } from "./i18n/languageName";
import type { Locale } from "./i18n/locale";
import { ImportErrorBox } from "./import/ImportErrorBox";
import { ImportPanel } from "./import/ImportPanel";
import { SourceBar } from "./import/SourceBar";
import { useDetections, useSettledPath } from "./import/useDetections";
import { useDrops } from "./import/useDrops";
import { Library } from "./player/Library";
import { Toast } from "./player/Overlays";
import { Player } from "./player/Player";
import type { Tab } from "./player/SidePanel";
import { useToast } from "./player/useToast";
import { QUEUE_KEY, dequeue, enqueue, neighbour, parseQueue, playing, pruned } from "./player/queue";
import { ProgressBar } from "./progress/ProgressBar";
import type { RunKind } from "./progress/job";
import type { EditsReport } from "./progress/job";
import { useJob } from "./progress/useJob";
import { PutBackDialog } from "./rerun/PutBackDialog";
import { RerunDialog } from "./rerun/RerunDialog";
import { RerunFollower } from "./rerun/RerunFollower";
import { type RecognitionState, SideRecognition } from "./rerun/SideRecognition";
import { type Running, hasEnded, useRerun } from "./rerun/useRerun";
import { fetchSetup } from "./manage/api";
import { SetupCard } from "./manage/SetupCard";
import type { Setup, ProfileId } from "./manage/types";
import { SettingsPage } from "./settings/SettingsPage";
import { ProblemBanner } from "./settings/ProblemBanner";
import { UpdateBanner } from "./settings/UpdateBanner";
import { START_DELAY_MS, useUpdates } from "./settings/useUpdates";
import { type Work, fetchBackendWork, windowWork } from "./settings/work";
import { useUiLanguageSync } from "./settings/useUiLanguageSync";
import { SettingsBar } from "./settings/SettingsBar";
import { SKIPPED_KEY, needsWizard } from "./wizard/firstRun";
import { Wizard } from "./wizard/Wizard";
import { KEY, parseSettings } from "./settings/settings";
import { readStored, writeStored } from "./storage";

/** Why the window went home. `processing` is a job that failed, and a null `reason` is its lost connection. */
interface ImportError {
  readonly processing: boolean;
  readonly reason: Said | null;
}

const explainImport = ({ processing, reason }: ImportError, t: Translate, locale: Locale): Explained => {
  const shown = reason === null ? { message: t("errors.backendLost"), detail: null, settings: false } : explain(reason, locale);
  return processing ? { ...shown, message: t("app.processingFailed", { reason: shown.message }) } : shown;
};

const failedImport = (error: unknown): Screen => ({ kind: "idle", error: { processing: false, reason: said(error) } });

type Screen =
  | { readonly kind: "idle"; readonly error?: ImportError }
  | { readonly kind: "settings" }
  | {
      readonly kind: "importing";
      readonly videoPath: string;
      readonly projectId: string;
      readonly jobId: string;
      /** How the run takes the speech. */
      readonly source: ProjectSource;
      /** The language the run translates into, or null for the one the project already had. */
      readonly target: string | null;
      readonly run: RunKind;
    }
  | {
      readonly kind: "playing";
      readonly videoPath: string;
      readonly projectId: string;
      readonly source: ProjectSource;
      /** The languages the project has a finished translation for. */
      readonly languages: readonly LanguageInfo[];
      readonly lang: string;
      /** The cues each language's translation could not do. */
      readonly failedCues: Readonly<Record<string, CueFailures>>;
      readonly loaded: Loaded;
      readonly playback: Playback;
      readonly notice: string | null;
      readonly openTab: Tab;
      readonly recognition: RecognitionState;
    };

/** The question on screen before subtitles are replaced. */
type Asking =
  | { readonly kind: "rerun"; readonly projectId: string; readonly videoPath: string }
  | { readonly kind: "putBack"; readonly projectId: string; readonly videoPath: string; readonly backup: Backup; readonly source: ProjectSource; readonly shown: readonly LanguageInfo[] };

const recognitionOf = (project: ProjectView): RecognitionState => ({
  older: project.olderRecognition && project.translatedLangs.length > 0,
  previous: project.previous,
  pending: project.pendingRerun,
});

const languagesOf = (project: ProjectView, known: readonly LanguageInfo[]) => project.translatedLangs.flatMap((code) => known.filter((l) => l.code === code));

/**
 * One read can fail while a swap or a put back moves the folders of a project, and opening the project
 * again repairs one that vanished, so a failed read is made once more after that.
 */
async function readTwice<T>(b: Backend, videoPath: string, read: () => Promise<T>): Promise<T> {
  try {
    return await read();
  } catch {
    await createProject(b, videoPath).catch(() => undefined);
    return read();
  }
}

/** `wanted` when the project has it, else the language last worked on. */
const langOf = (project: ProjectView, languages: readonly LanguageInfo[], wanted: string | null): string => {
  const has = (code: string | null) => languages.find((l) => l.code === code)?.code;
  return has(wanted) ?? has(project.activeLang) ?? languages[0]?.code ?? project.activeLang;
};

const editsNotice = ({ kept, unmatched }: EditsReport, { t, plural }: Pick<ReturnType<typeof useT>, "t" | "plural">): string | null => {
  const parts = [kept > 0 ? plural("edits.kept", kept) : "", unmatched > 0 ? plural("edits.unmatched", unmatched) : ""].filter(Boolean);
  return parts.length > 0 ? parts.join(t("edits.join")) : null;
};

const playingName = (screen: Extract<Screen, { kind: "playing" }>, locale: Locale) =>
  languageName(locale, screen.languages.find((l) => l.code === screen.lang) ?? { code: screen.lang });

const fileName = (path: string) => path.slice(Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/")) + 1);

function Importing({
  backend,
  screen,
  targetLabel,
  cpu,
  behindRerun,
  onDone,
  onStop,
}: {
  backend: Backend;
  screen: Extract<Screen, { kind: "importing" }>;
  /** The name of the language the run translates into. */
  targetLabel: string;
  /** The profile id when jobs run on the processor, else null. */
  cpu: ProfileId | null;
  /** A rerun of recognition on another video is ahead of this job. */
  behindRerun: boolean;
  onDone: (edits: EditsReport) => void;
  onStop: (error?: ImportError) => void;
}) {
  const { t } = useT();
  const view = useJob(backend, screen.jobId);
  useEffect(() => {
    if (view.kind === "done") onDone(view.edits);
    if (view.kind === "failed") onStop({ processing: true, reason: view.disconnected ? null : view.error });
    if (view.kind === "cancelled") onStop();
  }, [view, onDone, onStop]);
  return (
    <section className="importing" data-testid="importing">
      <div className="card importing-card">
        <div className="importing-head">
          <span className="badge-icon">
            <Film aria-hidden />
          </span>
          <div className="importing-title">
            <span className="eyebrow">{t("app.processing")}</span>
            <h2>{fileName(screen.videoPath)}</h2>
            <span className="path">{screen.videoPath}</span>
          </div>
        </div>
        <ProgressBar view={view} target={targetLabel} run={screen.run} />
        {behindRerun && view.kind === "waiting" && (
          <p className="note" data-testid="behind-rerun">
            <AudioLines className="icon" aria-hidden />
            {t("rerun.behind")}
          </p>
        )}
        {cpu && (
          <p className="note cloud" data-testid="importing-cpu">
            <Cpu className="icon" aria-hidden />
            {t("app.cpuRun")}
          </p>
        )}
        <button type="button" className="ghost" onClick={() => void cancelJob(backend, screen.jobId)}>
          <X className="icon" aria-hidden />
          {t("common.cancel")}
        </button>
      </div>
    </section>
  );
}

export function App() {
  const texts = useT();
  const { t, plural, locale } = texts;
  const [status, setStatus] = useState<BackendStatus>({ kind: "starting" });
  const [screen, setScreen] = useState<Screen>({ kind: "idle" });
  const [settings, setSettings] = useState(() => parseSettings(readStored(KEY)));
  const [queue, setQueue] = useState(() => parseQueue(readStored(QUEUE_KEY)));
  const [projects, setProjects] = useState<Projects>(NO_PROJECTS);
  const library = projects.items;
  const [languageNames, setLanguageNames] = useState<ReadonlyMap<string, string>>(new Map());
  const [dropping, setDropping] = useState(false);
  const [sourceLang, setSourceLang] = useState<SourceLang>(DEFAULT_SOURCE);
  const [wantedTarget, setWantedTarget] = useState("zh-TW");
  const [typedPath, setTypedPath] = useState("");
  const pickedByHand = useRef(false);
  const preselectedFor = useRef("");
  const [languageSet, setLanguageSet] = useState<LanguageSet>({ defaultCode: "zh-TW", languages: [], unavailable: {}, targets: {} });
  const target = targetFor(languageSet, sourceLang, wantedTarget);
  const [keepScript, setKeepScript] = useState(false);
  const picked = pickedSource(sourceLang, keepScript);
  const [adding, setAdding] = useState<readonly AddEntry[] | null>(null);
  const [batchRequest, setBatchRequest] = useState(0);
  const { toast, show: showToast, hide: hideToast } = useToast(9000);
  const [firstRun, setFirstRun] = useState<"checking" | "wizard" | "done">("checking");
  /** What the active profile still lacks, or null while that is not known. Not known is not ready. */
  const [setup, setSetup] = useState<Setup | null>(null);

  useEffect(() => {
    let stop: (() => void) | undefined;
    void watchBackend(setStatus).then((s) => (stop = s));
    return () => stop?.();
  }, []);

  useEffect(() => {
    writeStored(KEY, JSON.stringify(settings));
  }, [settings]);
  useEffect(() => {
    writeStored(QUEUE_KEY, JSON.stringify(queue));
  }, [queue]);

  const backend = status.kind === "ready" ? status.backend : null;
  useUiLanguageSync(backend);
  useEffect(() => {
    if (!backend) return;
    let alive = true;
    fetchSetup(backend).then(
      (found) => {
        if (!alive) return;
        setSetup(found);
        setFirstRun(needsWizard(found, readStored(SKIPPED_KEY) === "1") ? "wizard" : "done");
      },
      () => alive && setFirstRun("done"),
    );
    return () => {
      alive = false;
    };
  }, [backend]);
  const refreshSetup = useCallback(() => {
    if (backend) fetchSetup(backend).then(setSetup, () => setSetup(null));
  }, [backend]);
  const leaveWizard = useCallback((how: "finished" | "skipped") => {
    if (how === "skipped") writeStored(SKIPPED_KEY, "1");
    setSetup(null);
    setFirstRun("done");
  }, []);
  const batch = useBatch(backend);
  const { running, ended, follow, report, cancelling, forget } = useRerun();
  const [asking, setAsking] = useState<Asking | null>(null);
  /** Counts up when something the library shows has changed. */
  const [libraryTick, setLibraryTick] = useState(0);
  const screenRef = useRef(screen);
  screenRef.current = screen;
  const askWork = useCallback(() => (backend ? fetchBackendWork(backend) : Promise.resolve([])), [backend]);
  const [wizardHold, setWizardHold] = useState<Work>(null);
  const updates = useUpdates(
    windowWork(screen.kind === "importing" || running !== null, batch, wizardHold),
    START_DELAY_MS,
    backend ? askWork : null,
  );
  const banners = (
    <>
      {backend && <ProblemBanner backend={backend} screen={screen} queued={batch.items.length} />}
      <UpdateBanner updates={updates} />
    </>
  );
  useEffect(() => {
    if (backend) performance.mark("backend-ready");
  }, [backend]);

  const load = useCallback(async (b: Backend, projectId: string, lang: string): Promise<Loaded> => {
    const [cues, editedIds] = await Promise.all([fetchCues(b, projectId, lang), fetchEditedIds(b, projectId, lang)]);
    return { cues, editedIds };
  }, []);

  const show = useCallback(
    async (b: Backend, videoPath: string, projectId: string, notice: string | null = null, prefer: string | null = null, openTab: Tab = "cues") => {
      const read = async () => {
        const [project, known, playback] = await Promise.all([
          fetchProject(b, projectId),
          fetchLanguages(b),
          fetchPlayback(b, projectId).catch(() => NO_PLAYBACK),
        ]);
        const languages = languagesOf(project, known);
        const lang = langOf(project, languages, prefer);
        return { project, languages, lang, playback, loaded: await load(b, projectId, lang) };
      };
      let found = await readTwice(b, videoPath, read);
      const rerun = () => (found.project.activeJobKind === "rerecognize" ? found.project.activeJob : null);
      /* the rerun ended while the project was being read, so what was read may be what it replaced */
      const stale = rerun();
      if (stale !== null && ended.has(stale)) found = await read();
      const { project, languages, lang, playback, loaded } = found;
      setScreen({
        kind: "playing",
        videoPath,
        projectId,
        source: project.source,
        languages,
        lang,
        failedCues: project.failedCues,
        loaded,
        playback,
        notice: notice ?? (project.summaryFailed.includes(lang) ? t("app.summaryNotMade") : null),
        openTab,
        recognition: recognitionOf(project),
      });
      const job = rerun();
      if (job !== null && !ended.has(job)) follow(projectId, videoPath, job);
      setQueue((q) => playing(q, projectId));
    },
    [load, t, ended, follow],
  );

  /** Counts the times the files of the project on screen were replaced. Cues asked for before that are old. */
  const cuesReplaced = useRef(0);

  /** Reads the project on screen again after something replaced its files, and leaves the video playing. */
  const reload = useCallback(
    async (b: Backend, videoPath: string, projectId: string, notice: string | null) => {
      cuesReplaced.current += 1;
      const on = (s: Screen): s is Extract<Screen, { kind: "playing" }> => s.kind === "playing" && s.projectId === projectId;
      /* the player says a notice when it changes, so a repeat of the last one needs the gap */
      if (notice !== null) setScreen((s) => (on(s) ? { ...s, notice: null } : s));
      try {
        const { project, languages, lang, loaded } = await readTwice(b, videoPath, async () => {
          const [project, known] = await Promise.all([fetchProject(b, projectId), fetchLanguages(b)]);
          const languages = languagesOf(project, known);
          const now = screenRef.current;
          const lang = langOf(project, languages, on(now) ? now.lang : null);
          return { project, languages, lang, loaded: await load(b, projectId, lang) };
        });
        setScreen((s) =>
          on(s) ? { ...s, source: project.source, languages, lang, failedCues: project.failedCues, loaded, notice, recognition: recognitionOf(project) } : s,
        );
      } catch (e) {
        /* cues that may have been replaced must not stay where they can be saved */
        setScreen((s) => (on(s) ? failedImport(e) : s));
      }
    },
    [load],
  );

  const showLang = useCallback(
    async (code: string) => {
      if (!backend || screen.kind !== "playing") return;
      try {
        const seen = cuesReplaced.current;
        const loaded = await load(backend, screen.projectId, code);
        if (cuesReplaced.current !== seen) return;
        setScreen((s) => (s.kind === "playing" && s.projectId === screen.projectId ? { ...s, lang: code, loaded, notice: null } : s));
      } catch (e) {
        setScreen({ ...screen, notice: t("app.switchLanguageFailed", { reason: word(said(e), locale) }) });
      }
    },
    [backend, screen, load, t, locale],
  );

  const startImport = useCallback(
    async (videoPath: string, prefer: string | null = null, chosen: ProjectSource | null = null, wanted: string | null = null) => {
      if (!backend) return;
      pickedByHand.current = false;
      try {
        await allowVideo(videoPath);
        const project = await createProject(backend, videoPath);
        // A language list that has not arrived yet would let a pick through that the video language cannot be translated into.
        const known = languageSet.languages.length > 0 ? languageSet : await fetchLanguageSet(backend, t).catch(() => languageSet);
        const plan = planImport(project, chosen, wanted, known);
        /* a batch row names a language the video has, which opens whatever another language of it lacks */
        const has = prefer !== null && project.activeJob === null && project.translatedLangs.includes(prefer);
        if (has || plan.kind === "play") {
          const differs = chosen !== null && chosen.lang !== project.source.lang;
          const lacks = project.activeJobKind === "rerecognize" && plan.kind === "play" && plan.prefer !== null && !project.translatedLangs.includes(plan.prefer);
          const notice = lacks ? t("rerun.addAfter") : differs ? t("app.playedDirectly", { source: sourceLabel(project.source.lang, t) }) : null;
          await show(backend, videoPath, project.id, notice, prefer ?? (plan.kind === "play" ? plan.prefer : null));
          return;
        }
        const jobId = project.activeJob ?? (await startJob(backend, project.id, plan.source, plan.target, t));
        setScreen({ kind: "importing", videoPath, projectId: project.id, jobId, source: plan.source, target: plan.target, run: plan.addsTarget ? "target" : "full" });
      } catch (e) {
        setScreen(failedImport(e));
      }
    },
    [backend, show, languageSet, t],
  );

  const addTarget = useCallback(
    async (code: string) => {
      if (!backend || screen.kind !== "playing") return;
      try {
        const jobId = await startJob(backend, screen.projectId, screen.source, code, t);
        setScreen({ kind: "importing", videoPath: screen.videoPath, projectId: screen.projectId, jobId, source: screen.source, target: code, run: "target" });
      } catch (e) {
        setScreen({ ...screen, notice: t("app.addTargetFailed", { reason: word(said(e), locale) }) });
      }
    },
    [backend, screen, t, locale],
  );

  const makeSummary = useCallback(async () => {
    if (!backend || screen.kind !== "playing") return;
    try {
      const jobId = await startSummary(backend, screen.projectId, screen.lang, t);
      setScreen({ kind: "importing", videoPath: screen.videoPath, projectId: screen.projectId, jobId, source: screen.source, target: screen.lang, run: "summary" });
    } catch (e) {
      setScreen({ ...screen, notice: t("app.summaryFailed", { reason: word(said(e), locale) }) });
    }
  }, [backend, screen, t, locale]);

  const chooseSource = useCallback((code: SourceLang) => {
    pickedByHand.current = true;
    setSourceLang(code);
  }, []);
  const importPath = useSettledPath(typedPath, screen.kind === "idle" || screen.kind === "settings");
  const detections = useDetections(backend, importPath === "" ? [] : [importPath]);
  const found = importPath === "" ? undefined : detections.get(importPath);
  useEffect(() => {
    if (!isDetection(found) || preselectedFor.current === importPath) return;
    preselectedFor.current = importPath;
    const code = preselect(found, pickedByHand.current, languageSet.unavailable);
    if (code !== null) setSourceLang(code);
  }, [found, importPath, languageSet.unavailable]);

  const screenKind = screen.kind;
  const playingId = screen.kind === "playing" ? screen.projectId : null;
  /* settings can delete, download or switch the profile, and the wizard downloads: ask again on the way back home,
     and when a run starts straight from the settings, because its screen says whether the processor does the work */
  useEffect(() => {
    if ((screenKind === "idle" || screenKind === "importing") && firstRun === "done") refreshSetup();
  }, [screenKind, firstRun, refreshSetup]);
  const incomplete = setup !== null && setup.missing.length > 0 ? setup : null;
  const complete = setup !== null && setup.missing.length === 0;
  const setupCard = backend && incomplete && <SetupCard backend={backend} setup={incomplete} onChanged={refreshSetup} />;
  /** Changes when the queue takes up, lets go of or ends a video, which moves it in the lists. */
  const queueStates = batch.items.map((i) => `${i.id}:${i.state}`).join();
  useEffect(() => {
    if (!backend || screenKind === "importing") return;
    let alive = true;
    void Promise.all([fetchLibrary(backend), fetchLanguageSet(backend, t)]).then(
      ([found, set]) => {
        if (!alive) return;
        setProjects(found);
        setLanguageSet(set);
        setSourceLang((picked) => usableSource(picked, set.unavailable));
        setLanguageNames(new Map(set.languages.map((l) => [l.code, languageName(locale, l)])));
        setQueue((q) => pruned(q, new Set(found.items.map((i) => i.id))));
      },
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [backend, screenKind, playingId, queueStates, libraryTick, running?.jobId, t, locale]);

  useDrops(
    backend !== null,
    (paths) => {
      const [first] = paths;
      if (first && paths.length === 1 && classifyPath(first) === "file") void startImport(first, null, picked, target);
      else if (paths.length > 0) setAdding(rowsFor(paths, [target], sourceLang));
    },
    setDropping,
  );

  const playItem = useCallback((item: LibraryItem) => void startImport(item.videoPath), [startImport]);

  /** The end of a rerun: the player reads the project again, or a message says what happened. */
  const settle = useCallback(
    async (b: Backend, { jobId, projectId, videoPath, view }: Running) => {
      const lost = view.kind === "failed" && view.disconnected === true;
      const message =
        view.kind === "done"
          ? t("rerun.done")
          : view.kind === "failed"
            ? lost
              ? t("errors.backendLost")
              : t("rerun.failed", { reason: explain(view.error, locale).message })
            : t("rerun.cancelled");
      /* a lost connection does not say that the job ended, so opening the video again follows it again */
      if (lost) ended.delete(jobId);
      const now = screenRef.current;
      if (now.kind === "playing" && now.projectId === projectId) {
        /* nothing is known about the files then, so no cue stays where it can be saved */
        if (lost) setScreen({ kind: "idle", error: { processing: true, reason: null } });
        else await reload(b, videoPath, projectId, message);
      } else {
        const open = now.kind === "importing" ? undefined : { label: t("rerun.open"), run: () => void startImport(videoPath) };
        showToast({ text: t("rerun.toast", { video: fileName(videoPath), message }), error: view.kind === "failed", action: open });
      }
      forget(jobId);
      setLibraryTick((n) => n + 1);
    },
    [reload, startImport, showToast, forget, ended, t, locale],
  );
  useEffect(() => {
    if (!backend || !running || !hasEnded(running.view) || ended.has(running.jobId)) return;
    ended.add(running.jobId);
    void settle(backend, running);
  }, [backend, running, ended, settle]);

  const batchRuns = useCallback((projectId: string) => batch.items.some((i) => i.projectId === projectId && i.state === "running"), [batch.items]);
  /** Why nothing may replace the subtitles of a project now, or null. */
  const replaceBlocked = (projectId: string): string | null => {
    if (running) return running.projectId === projectId ? t("rerun.busyThis") : null;
    return batchRuns(projectId) ? t("rerun.busyBatch") : null;
  };
  /** One rerun at a time, so another video's rerun blocks a new one too. */
  const rerunBlocked = (projectId: string): string | null =>
    running && running.projectId !== projectId ? t("rerun.busyElsewhere") : replaceBlocked(projectId);

  const startedRerun = (asked: Extract<Asking, { kind: "rerun" }>, jobId: string) => {
    follow(asked.projectId, asked.videoPath, jobId);
    setAsking(null);
    /* the screen may have moved on while the request was out */
    const now = screenRef.current;
    if (now.kind === "playing" && now.projectId === asked.projectId) setScreen({ ...now, notice: null });
    else void startImport(asked.videoPath);
  };

  const cancelRerun = () => {
    if (!backend || !running) return;
    const { jobId } = running;
    cancelling(jobId, true);
    cancelJob(backend, jobId).catch(() => cancelling(jobId, false));
  };

  const dismissOlder = async (projectId: string) => {
    if (!backend) return;
    const mine = (s: Screen): s is Extract<Screen, { kind: "playing" }> => s.kind === "playing" && s.projectId === projectId;
    try {
      await putPlayback(backend, projectId, { dismissRecognition: true });
      setScreen((s) => (mine(s) ? { ...s, recognition: { ...s.recognition, older: false } } : s));
      setLibraryTick((n) => n + 1);
    } catch (e) {
      setScreen((s) => (mine(s) ? { ...s, notice: t("rerun.dismissFailed", { reason: word(said(e), locale) }) } : s));
    }
  };

  /** A saved edit keeps a ready rerun from replacing the subtitles by itself, so the panel asks what holds now. */
  const waitingId = screen.kind === "playing" && screen.recognition.pending?.state === "ready" ? screen.projectId : null;
  const rereadPending = useCallback(() => {
    if (!backend || waitingId === null) return;
    void fetchProject(backend, waitingId).then(
      (project) => setScreen((s) => (s.kind === "playing" && s.projectId === waitingId ? { ...s, recognition: recognitionOf(project) } : s)),
      () => undefined,
    );
  }, [backend, waitingId]);

  const closePutBack = () => {
    setAsking(null);
    setLibraryTick((n) => n + 1);
  };
  const resumeItem = useCallback((item: UnfinishedItem) => void startImport(item.videoPath, null, null, item.target), [startImport]);
  const stepVideo = useCallback(
    (dir: 1 | -1) => {
      const id = neighbour(queue, dir);
      const item = library.find((i) => i.id === id);
      if (item) playItem(item);
    },
    [queue, library, playItem],
  );
  const patchSettings = useCallback((patch: Partial<typeof settings>) => setSettings((s) => ({ ...s, ...patch })), []);
  const libraryView = backend && (
    <Library
      backend={backend}
      items={library}
      unfinished={projects.unfinished}
      onResume={resumeItem}
      queue={queue}
      currentId={playingId}
      names={languageNames}
      onPlay={playItem}
      onEnqueue={(id) => setQueue((q) => enqueue(q, id))}
      onDequeue={(id) => setQueue((q) => dequeue(q, id))}
      onQueueAll={() => setQueue((q) => library.reduce((acc, i) => enqueue(acc, i.id), q))}
      rerun={{
        running,
        blocked: (item) => (item.exists ? rerunBlocked(item.id) : t("player.lib.missing")),
        onRerun: (item) => setAsking({ kind: "rerun", projectId: item.id, videoPath: item.videoPath }),
      }}
    />
  );

  const experimentalPick = screen.kind !== "playing" && isExperimentalTarget(languageSet, sourceLang, target);
  const playingScreen = screen.kind === "playing" ? screen : null;
  const batchRunsThis = playingScreen !== null && batchRuns(playingScreen.projectId);
  const runningHere = playingScreen !== null && running?.projectId === playingScreen.projectId ? running : null;
  const addBlocked = runningHere ? t("rerun.busyThis") : batchRunsThis ? t("app.addTargetBlocked") : null;
  const askRerun = () => {
    if (playingScreen) setAsking({ kind: "rerun", projectId: playingScreen.projectId, videoPath: playingScreen.videoPath });
  };
  const askPutBack = () => {
    const backup = playingScreen?.recognition.previous;
    if (!playingScreen || !backup) return;
    const { projectId, videoPath, source, languages: shown } = playingScreen;
    setAsking({ kind: "putBack", projectId, videoPath, backup, source, shown });
  };
  const experimental = new Set(
    playingScreen?.languages.filter((l) => isExperimentalTarget(languageSet, playingScreen.source.lang, l.code)).map((l) => l.code),
  );
  const addable = playingScreen
    ? targetsOf(languageSet, playingScreen.source.lang).filter((t) => !playingScreen.languages.some((l) => l.code === t.code))
    : [];
  const total = overall(batch.items);
  const badge = batch.items.length > 0 ? `${total.finished}/${total.total}` : null;
  const openItem = useCallback((item: BatchItem) => void startImport(item.videoPath, item.lang), [startImport]);
  const showQueue = useCallback(() => {
    if (screen.kind === "playing") setBatchRequest((n) => n + 1);
    else setScreen({ kind: "idle" });
    window.setTimeout(() => document.querySelector('[data-testid="batch-panel"]')?.scrollIntoView({ block: "nearest" }), 50);
  }, [screen.kind]);
  const batchView = backend && (
    <BatchPanel
      backend={backend}
      batch={batch}
      languages={languageSet.languages}
      onOpen={openItem}
      onAdd={() => setAdding([])}
      onError={(text) => showToast({ text, error: true })}
    />
  );

  const finishedN = batch.finished?.n ?? 0;
  const seenFinished = useRef(finishedN);
  const pathBox = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (finishedN === seenFinished.current) return;
    seenFinished.current = finishedN;
    const c = batch.finished?.counts;
    if (!c) return;
    const text = [
      t("queue.finished", { done: c.done }),
      c.failed > 0 ? t("queue.finishedFailed", { n: c.failed }) : "",
      c.cancelled > 0 ? t("queue.finishedCancelled", { n: c.cancelled }) : "",
    ].join("");
    showToast({ text, action: { label: t("queue.view"), run: showQueue } });
    void notifyWindows(t("queue.notifyTitle"), text);
  }, [finishedN, batch.finished, showToast, showQueue, t]);

  const failure = screen.kind === "idle" && screen.error ? { error: screen.error, ...explainImport(screen.error, t, locale) } : null;
  const importing = screen.kind === "importing" ? screen : null;
  const finishImport = useCallback(
    (edits: EditsReport) => {
      if (backend && importing) {
        show(backend, importing.videoPath, importing.projectId, editsNotice(edits, texts), importing.target, importing.run === "summary" ? "summary" : "cues").catch((e: unknown) =>
          setScreen(failedImport(e)),
        );
      }
    },
    [backend, importing, show, texts],
  );
  /* a run whose summary alone failed has its subtitles, so it ends in the player and not on the home screen */
  const stopImport = useCallback(
    (error?: ImportError) => {
      const home = () => setScreen({ kind: "idle", ...(error ? { error } : {}) });
      const reason = error?.reason;
      if (!backend || !importing || !reason) {
        home();
        return;
      }
      const open = async () => {
        const project = await fetchProject(backend, importing.projectId);
        const lang = importing.target ?? project.activeLang;
        if (!project.summaryFailed.includes(lang)) return home();
        await show(backend, importing.videoPath, importing.projectId, t("app.summaryFailed", { reason: word(reason, locale) }), lang, "summary");
      };
      open().catch(home);
    },
    [backend, importing, show, t, locale],
  );

  if (backend && firstRun === "wizard") {
    return (
      <div className="app wizard-app">
        <main>
          {banners}
          <Wizard backend={backend} onExit={leaveWizard} onWork={setWizardHold} />
        </main>
      </div>
    );
  }

  return (
    <div className="app">
      <div className="app-top">
        <header>
          {backend && (
            <div className="tool-icons">
              {screen.kind !== "idle" && (
                <button
                  type="button"
                  className="ghost icon-only"
                  data-testid="home"
                  title={t("app.libraryTitle")}
                  aria-label={t("app.library")}
                  onClick={() => setScreen({ kind: "idle" })}
                  disabled={screen.kind === "importing"}
                >
                  <Home className="icon" aria-hidden />
                </button>
              )}
              <button
                type="button"
                className="icon-only"
                title={t("app.batchTitle")}
                aria-label={t("app.batch")}
                data-testid="batch-open-add"
                onClick={() => setAdding([])}
              >
                <ListPlus className="icon" aria-hidden />
              </button>
              {badge && (
                <button
                  type="button"
                  className="icon-only queue-chip"
                  data-testid="queue-chip"
                  data-active={total.active}
                  title={total.etaS !== null ? t("app.queueEta", { badge, eta: formatEta(total.etaS, t) }) : t("app.queue", { badge })}
                  aria-label={t("app.queue", { badge })}
                  onClick={showQueue}
                >
                  <Layers className="icon" aria-hidden />
                  <span className="chip-badge">{badge}</span>
                  {total.active && (
                    <span className="chip-percent" style={{ width: `${Math.round(total.fraction * 100)}%` }} />
                  )}
                </button>
              )}
              <button
                type="button"
                className="ghost icon-only"
                data-testid="settings-open"
                title={t("app.settingsTitle")}
                aria-label={t("app.settings")}
                aria-pressed={screen.kind === "settings"}
                disabled={screen.kind === "importing"}
                onClick={() => setScreen(screen.kind === "settings" ? { kind: "idle" } : { kind: "settings" })}
              >
                <Settings className="icon" aria-hidden />
              </button>
            </div>
          )}
          <ImportPanel
            busy={!backend || screen.kind === "importing"}
            sourceLang={sourceLang}
            unavailable={languageSet.unavailable}
            onSourceLang={chooseSource}
            targets={targetsOf(languageSet, sourceLang)}
            target={target}
            onTarget={setWantedTarget}
            withPicker={screen.kind !== "playing"}
            onImport={(p) => void startImport(p, null, picked, target)}
            onPath={setTypedPath}
            pathBox={pathBox}
          />
          {screen.kind === "playing" && (
            <SettingsBar langName={playingName(screen, locale)} settings={settings} onChange={setSettings} />
          )}
        </header>
        <SourceBar
          playing={screen.kind === "playing"}
          busy={!backend}
          sourceLang={sourceLang}
          unavailable={languageSet.unavailable}
          onSourceLang={chooseSource}
          keepScript={keepScript}
          onKeepScript={setKeepScript}
          found={found}
          experimentalPick={experimentalPick}
        />
      </div>
      <main>
        {banners}
        {status.kind === "starting" && (
          <div className="empty" data-testid="starting">
            <LoaderCircle className="spin" aria-hidden />
            <p>{t("app.starting")}</p>
          </div>
        )}
        {status.kind === "failed" && (
          <pre className="error" role="alert" data-testid="backend-failed">
            {word(status.error, locale)}
          </pre>
        )}
        {backend && firstRun === "checking" && (
          <div className="empty" data-testid="checking">
            <LoaderCircle className="spin" aria-hidden />
            <p>{t("app.checkingModels")}</p>
          </div>
        )}
        {backend && screen.kind === "settings" && <SettingsPage backend={backend} updates={updates} />}
        {failure && (
          <ImportErrorBox
            occasion={failure.error}
            message={failure.message}
            detail={failure.detail}
            onSettings={failure.settings ? () => setScreen({ kind: "settings" }) : null}
            onClose={() => {
              setScreen({ kind: "idle" });
              pathBox.current?.focus();
            }}
          />
        )}
        {screen.kind === "idle" && backend && firstRun === "done" && (
          <div className="home">
            <div className="empty" data-testid="ready">
              <span className="empty-mark">
                <Captions aria-hidden />
              </span>
              <h1>{t("app.importHeading")}</h1>
              <p>{t("app.importHint")}</p>
              {complete && (
                <span className="status-pill">
                  <span className="dot" />
                  {t("app.ready")}
                </span>
              )}
            </div>
            {setupCard}
            <div className="home-batch">{batchView}</div>
            {library.length + projects.unfinished.length > 0 && <div className="home-library">{libraryView}</div>}
          </div>
        )}
        {backend && importing && (
          <Importing
            backend={backend}
            screen={importing}
            targetLabel={languageName(locale, targetLanguage(languageSet, importing.source.lang, importing.target ?? languageSet.defaultCode))}
            cpu={setup?.onCpu ? setup.profile : null}
            behindRerun={running !== null && running.projectId !== importing.projectId}
            onDone={finishImport}
            onStop={stopImport}
          />
        )}
        {backend && screen.kind === "playing" && (
          <Player
            backend={backend}
            projectId={screen.projectId}
            videoPath={screen.videoPath}
            source={screen.source}
            settings={settings}
            languages={screen.languages}
            lang={screen.lang}
            onLang={(code) => void showLang(code)}
            experimental={experimental}
            addable={addable}
            onAddTarget={(code) => void addTarget(code)}
            addBlocked={addBlocked}
            openTab={screen.openTab}
            onMakeSummary={() => void makeSummary()}
            onSaved={rereadPending}
            summaryBlocked={runningHere ? t("rerun.busyThis") : batchRunsThis ? t("app.summaryBlocked") : null}
            locked={runningHere ? t("rerun.locked") : null}
            notices={
              <SideRecognition
                state={screen.recognition}
                running={runningHere}
                sourceLang={screen.source.lang}
                languages={languageSet}
                rerunBlocked={rerunBlocked(screen.projectId)}
                putBackBlocked={replaceBlocked(screen.projectId)}
                onRerun={askRerun}
                onPutBack={askPutBack}
                onDismiss={() => void dismissOlder(screen.projectId)}
                onCancel={cancelRerun}
              />
            }
            langTools={
              <button
                type="button"
                className="ghost icon-button"
                data-testid="rerecognize"
                title={rerunBlocked(screen.projectId) ?? t("rerun.action")}
                aria-label={t("rerun.action")}
                disabled={rerunBlocked(screen.projectId) !== null}
                onClick={askRerun}
              >
                <AudioLines className="icon" aria-hidden />
              </button>
            }
            failures={screen.failedCues[screen.lang]}
            loaded={screen.loaded}
            notice={screen.notice}
            playback={screen.playback}
            hasPrevVideo={neighbour(queue, -1) !== null}
            hasNextVideo={neighbour(queue, 1) !== null}
            onStep={stepVideo}
            onSettings={patchSettings}
            library={libraryView}
            batch={batchView}
            batchBadge={badge}
            batchRequest={batchRequest}
          />
        )}
      </main>
      {adding && backend && (
        <AddDialog
          backend={backend}
          languages={languageSet}
          initial={adding}
          initialKeepScript={keepScript}
          onClose={() => setAdding(null)}
          onAdded={(n) => n > 0 && showToast({ text: plural("queue.added", n), action: { label: t("queue.view"), run: showQueue } })}
        />
      )}
      {backend && running && <RerunFollower key={running.jobId} backend={backend} jobId={running.jobId} onView={report} />}
      {backend && asking?.kind === "rerun" && (
        <RerunDialog
          backend={backend}
          projectId={asking.projectId}
          videoName={fileName(asking.videoPath)}
          languages={languageSet}
          onClose={() => setAsking(null)}
          onStarted={(jobId) => startedRerun(asking, jobId)}
        />
      )}
      {backend && asking?.kind === "putBack" && (
        <PutBackDialog
          backend={backend}
          projectId={asking.projectId}
          backup={asking.backup}
          source={asking.source}
          shown={asking.shown}
          languages={languageSet}
          onClose={closePutBack}
          onDone={async () => {
            await reload(backend, asking.videoPath, asking.projectId, t("rerun.putBack.done"));
            closePutBack();
          }}
          onRefused={() => reload(backend, asking.videoPath, asking.projectId, null)}
        />
      )}
      {batch.countdown && backend && <CountdownModal countdown={batch.countdown} onCancel={() => void cancelPower(backend)} />}
      <div className="app-toast">
        <Toast toast={toast} onClose={hideToast} />
      </div>
      {dropping && (
        <div className="drop-hint" data-testid="drop-hint">
          {t("app.dropHint")}
        </div>
      )}
    </div>
  );
}
