import { AudioLines, AudioWaveform, Captions, Cpu, Film, Home, Languages, Layers, ListPlus, LoaderCircle, Settings, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { isDetection, judge, sureLanguage } from "./api/detect";
import { planImport } from "./api/importPlan";
import { CHINESE, type ProjectSource, type SourceLang, pickedSource, sourceLabel, usableSource } from "./api/sourceLang";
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
import { AddDialog, type Draft, pathKey, rowsFor } from "./batch/AddDialog";
import { cancelPower } from "./batch/api";
import { BatchPanel } from "./batch/BatchPanel";
import { CountdownModal } from "./batch/CountdownModal";
import { type BatchItem, finishedText, formatEta, isFinished, overall } from "./batch/model";
import { notifyWindows } from "./batch/notify";
import { classifyPath } from "./batch/paths";
import { useBatch } from "./batch/useBatch";
import { type LibraryItem, NO_PLAYBACK, NO_PROJECTS, type Playback, type Projects, type UnfinishedItem, fetchLibrary, fetchPlayback, putPlayback } from "./api/library";
import type { Loaded } from "./editor/useCueEditing";
import type { Translate } from "./i18n";
import { type Explained, explain } from "./i18n/explain";
import { useT } from "./i18n/I18nProvider";
import { type Said, said, word } from "./i18n/notice";
import { languageName } from "./i18n/languageName";
import type { Locale } from "./i18n/locale";
import { ImportErrorBox } from "./import/ImportErrorBox";
import { ImportPanel } from "./import/ImportPanel";
import { LanguageGate } from "./import/LanguageGate";
import { SourceBar } from "./import/SourceBar";
import { heardOf, useDetections, useSettledPath } from "./import/useDetections";
import { useDrops } from "./import/useDrops";
import { Library } from "./player/Library";
import { Toast } from "./player/Overlays";
import { Player } from "./player/Player";
import type { Tab } from "./player/SidePanel";
import { lastShown, rememberShown } from "./player/lastShown";
import { useToast } from "./player/useToast";
import { QUEUE_KEY, dequeue, enqueue, neighbour, parseQueue, playing, pruned } from "./player/queue";
import { AddToList } from "./playlists/AddToList";
import { stepInList } from "./playlists/model";
import { usePlaylists } from "./playlists/usePlaylists";
import { ProgressBar } from "./progress/ProgressBar";
import type { RunKind } from "./progress/job";
import type { EditsReport } from "./progress/job";
import { useJob } from "./progress/useJob";
import { DeleteDialog } from "./deletion/DeleteDialog";
import { PutBackDialog } from "./rerun/PutBackDialog";
import { RerunDialog } from "./rerun/RerunDialog";
import { RerunFollower } from "./rerun/RerunFollower";
import { type RecognitionState, SideRecognition } from "./rerun/SideRecognition";
import { type Running, hasEnded, useRerun } from "./rerun/useRerun";
import { whyFailed } from "./rerun/words";
import { fetchSetup } from "./manage/api";
import { SetupCard } from "./manage/SetupCard";
import type { Setup, ProfileId } from "./manage/types";
import { type Section, SettingsPage } from "./settings/SettingsPage";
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
import { NO_TERMS, type TermChoice } from "./api/termLists";
import { TermFixView } from "./terms/TermFixView";
import { TermListPick } from "./terms/TermListPick";
import { useTermsEditor } from "./terms/useTermsEditor";
import { TermTools } from "./terms/TermTools";
import { useLastChoice, useProjectTerms } from "./terms/useChoice";
import { useTermFix } from "./terms/useTermFix";
import { useTermLists } from "./terms/useTermLists";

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
  /** `section` is the one the page opens on, such as the term lists from a picker. */
  | { readonly kind: "settings"; readonly section?: Section }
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
      /** The video language was heard, not picked. */
      readonly detected: boolean;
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

/** What an import says about the video language. A null one (the library, the queue, a resume) leaves the project its own. */
type Spoken =
  /** The toolbar or a drop: a new video's language is still to be settled. `lang` is the pick made by hand, if any. */
  | { readonly kind: "pick"; readonly lang: SourceLang | null; readonly keepScript: boolean }
  | { readonly kind: "settled"; readonly source: ProjectSource; readonly detected: boolean };

/** A video whose import waits for its language. */
interface Gate {
  readonly videoPath: string;
  readonly prefer: string | null;
  readonly wanted: string | null;
  readonly picked: SourceLang | null;
  readonly keepScript: boolean;
  /** The term lists the person had on when they asked, which the run uses when the language is settled. */
  readonly terms: TermChoice;
  /** `looking`: not yet known whether the video is new. `choosing`: the person will not wait for the guess. */
  readonly stage: "looking" | "detecting" | "choosing";
}

/** The question on screen before subtitles are replaced. */
interface Asking {
  readonly kind: "rerun" | "putBack";
  readonly projectId: string;
  readonly videoPath: string;
}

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

/** The first of `wanted` the project has, else the language last worked on. */
const langOf = (project: ProjectView, languages: readonly LanguageInfo[], ...wanted: (string | null)[]): string => {
  const has = (code: string | null) => languages.find((l) => l.code === code)?.code;
  return [...wanted, project.activeLang].map(has).find((code) => code !== undefined) ?? languages[0]?.code ?? project.activeLang;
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
        {screen.run === "full" && (
          <p className="note" data-testid="importing-source">
            <Languages className="icon" aria-hidden />
            {t(screen.detected ? "app.runSourceDetected" : "app.runSource", { source: sourceLabel(screen.source.lang, t), target: targetLabel })}
          </p>
        )}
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
  const termsEditor = useTermsEditor();
  const [settings, setSettings] = useState(() => parseSettings(readStored(KEY)));
  const [queue, setQueue] = useState(() => parseQueue(readStored(QUEUE_KEY)));
  const [projects, setProjects] = useState<Projects>(NO_PROJECTS);
  const library = projects.items;
  const [languageNames, setLanguageNames] = useState<ReadonlyMap<string, string>>(new Map());
  const [dropping, setDropping] = useState(false);
  /** The video language the person picked by hand for the next new video, or null. */
  const [picked, setPicked] = useState<SourceLang | null>(null);
  const [wantedTarget, setWantedTarget] = useState("zh-TW");
  const [typedPath, setTypedPath] = useState("");
  const [languageSet, setLanguageSet] = useState<LanguageSet>({ defaultCode: "zh-TW", languages: [], unavailable: {}, targets: {} });
  const [keepScript, setKeepScript] = useState(false);
  const [gate, setGate] = useState<Gate | null>(null);
  /** Counts the imports asked for, so that one that was replaced or cancelled asks nothing. */
  const importTurn = useRef(0);
  /** Until the library has been read once, which is when a job from before a reload is found. */
  const firstLook = useRef(true);
  const gateRef = useRef(gate);
  gateRef.current = gate;
  const [adding, setAdding] = useState<readonly Draft[] | null>(null);
  const [batchRequest, setBatchRequest] = useState(0);
  const [redoRequest, setRedoRequest] = useState(0);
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
  const { running, ended, lost, follow, find, report, cancelling, forget } = useRerun();
  const [asking, setAsking] = useState<Asking | null>(null);
  /** The video the person is asked about deleting from the library. */
  const [deleting, setDeleting] = useState<{ readonly id: string; readonly title: string } | null>(null);
  /** The library video the person is putting in playlists. */
  const [addingTo, setAddingTo] = useState<LibraryItem | null>(null);
  /** The playlist whose videos the library shows in place of all of them. */
  const [openList, setOpenList] = useState<string | null>(null);
  /** The playlist a video was opened from. It gives the next and previous video while that video plays. */
  const [listPlay, setListPlay] = useState<{ readonly listId: string; readonly projectId: string } | null>(null);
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
      {backend && <ProblemBanner backend={backend} screen={screen} queued={batch.items.length} finished={batch.items.filter((i) => isFinished(i.state)).length} />}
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
        const lang = langOf(project, languages, prefer, lastShown(projectId));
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
        setScreen((s) => (on(s) ? { kind: "idle", error: { processing: false, reason: whyFailed(e, t) } } : s));
      }
    },
    [load, t],
  );

  /**
   * Says why a request of the player failed. The answer can come late, over another video or over
   * subtitles read since the request, so it changes only the notice of the player that is there.
   */
  const sayFailed = useCallback(
    (projectId: string, key: "app.switchLanguageFailed" | "app.addTargetFailed" | "app.summaryFailed" | "rerun.dismissFailed" | "terms.pick.saveFailed", e: unknown) => {
      const notice = t(key, { reason: word(whyFailed(e, t), locale) });
      setScreen((s) => (s.kind === "playing" && s.projectId === projectId ? { ...s, notice } : s));
    },
    [t, locale],
  );

  const showLang = useCallback(
    async (code: string) => {
      if (!backend || screen.kind !== "playing") return;
      const seen = cuesReplaced.current;
      try {
        const loaded = await load(backend, screen.projectId, code);
        if (cuesReplaced.current !== seen) return;
        setScreen((s) => (s.kind === "playing" && s.projectId === screen.projectId ? { ...s, lang: code, loaded, notice: null } : s));
      } catch (e) {
        if (cuesReplaced.current === seen) sayFailed(screen.projectId, "app.switchLanguageFailed", e);
      }
    },
    [backend, screen, load, sayFailed],
  );

  const startImport = useCallback(
    async (videoPath: string, prefer: string | null = null, spoken: Spoken | null = null, wanted: string | null = null, terms: TermChoice | null = null) => {
      if (!backend) return;
      const turn = ++importTurn.current;
      const waiting = gateRef.current;
      if (waiting !== null && waiting.videoPath !== videoPath) showToast({ text: t("gate.replaced", { video: fileName(waiting.videoPath) }), error: true });
      setGate(spoken?.kind === "pick" ? { videoPath, prefer, wanted, picked: spoken.lang, keepScript: spoken.keepScript, terms: terms ?? NO_TERMS, stage: "looking" } : null);
      try {
        await allowVideo(videoPath);
        const project = await createProject(backend, videoPath);
        // A language list that has not arrived yet would let a pick through that the video language cannot be translated into.
        const known = languageSet.languages.length > 0 ? languageSet : await fetchLanguageSet(backend, t).catch(() => languageSet);
        if (spoken?.kind === "pick" && turn !== importTurn.current) return;
        const chosen = spoken === null ? null : spoken.kind === "settled" ? spoken.source : spoken.lang === null ? null : pickedSource(spoken.lang, spoken.keepScript);
        const plan = planImport(project, chosen, wanted, known);
        /* a batch row names a language the video has, which opens whatever another language of it lacks */
        const has = prefer !== null && project.activeJob === null && project.translatedLangs.includes(prefer);
        if (has || plan.kind === "play") {
          setGate(null);
          const differs = chosen !== null && chosen.lang !== project.source.lang;
          const lacks = project.activeJobKind === "rerecognize" && plan.kind === "play" && plan.prefer !== null && !project.translatedLangs.includes(plan.prefer);
          const notice = lacks ? t("rerun.addAfter") : differs ? t("app.playedDirectly", { source: sourceLabel(project.source.lang, t) }) : null;
          await show(backend, videoPath, project.id, notice, prefer ?? (plan.kind === "play" ? plan.prefer : null));
          return;
        }
        if (spoken?.kind === "pick" && project.activeJob === null && project.translatedLangs.length === 0) {
          setGate((g) => g && { ...g, stage: "detecting" });
          return;
        }
        setGate(null);
        const theirs = project.activeJob === null ? null : (project.activeJobLangs ?? null);
        const source = project.activeJob === null ? plan.source : { ...project.source, lang: theirs?.source ?? project.source.lang };
        const goal = theirs?.target ?? plan.target;
        const jobId = project.activeJob ?? (await startJob(backend, project.id, source, plan.target, t, terms));
        const detected = project.activeJob === null && spoken?.kind === "settled" && spoken.detected;
        if (spoken?.kind === "settled") setPicked(null);
        const run: RunKind = project.activeJobKind === "summary" ? "summary" : plan.addsTarget ? "target" : "full";
        setScreen({ kind: "importing", videoPath, projectId: project.id, jobId, source, target: goal, run, detected });
      } catch (e) {
        if (turn !== importTurn.current) return;
        setGate(null);
        setScreen(failedImport(e));
      }
    },
    [backend, show, languageSet, t, showToast],
  );

  /** Goes to the progress of a job that was running before this window loaded, unless the person has moved on. */
  const followRunning = useCallback(
    async (videoPath: string) => {
      if (!backend) return;
      const turn = importTurn.current;
      try {
        await allowVideo(videoPath);
        const project = await createProject(backend, videoPath);
        const { id: projectId, activeJob: jobId, activeJobLangs: langs } = project;
        /* a correction with term lists runs over finished subtitles, which the player shows and follows */
        if (project.activeJobKind === "term_fix") {
          if (turn === importTurn.current && screenRef.current.kind === "idle") await show(backend, videoPath, project.id);
          return;
        }
        if (turn !== importTurn.current || jobId === null || !langs) return;
        const source = { ...project.source, lang: langs.source };
        const run: RunKind = project.activeJobKind === "summary" ? "summary" : project.translatedLangs.length > 0 ? "target" : "full";
        setScreen((s) => (s.kind === "idle" && !s.error ? { kind: "importing", videoPath, projectId, jobId, source, target: langs.target, run, detected: false } : s));
      } catch {
        /* the lists still show the video */
      }
    },
    [backend, show],
  );

  const addTarget = useCallback(
    async (code: string) => {
      if (!backend || screen.kind !== "playing") return;
      try {
        const jobId = await startJob(backend, screen.projectId, screen.source, code, t);
        setScreen({ kind: "importing", videoPath: screen.videoPath, projectId: screen.projectId, jobId, source: screen.source, target: code, run: "target", detected: false });
      } catch (e) {
        sayFailed(screen.projectId, "app.addTargetFailed", e);
      }
    },
    [backend, screen, t, sayFailed],
  );

  const makeSummary = useCallback(async () => {
    if (!backend || screen.kind !== "playing") return;
    try {
      const jobId = await startSummary(backend, screen.projectId, screen.lang, t);
      setScreen({ kind: "importing", videoPath: screen.videoPath, projectId: screen.projectId, jobId, source: screen.source, target: screen.lang, run: "summary", detected: false });
    } catch (e) {
      sayFailed(screen.projectId, "app.summaryFailed", e);
    }
  }, [backend, screen, t, sayFailed]);

  const importPath = useSettledPath(typedPath, screen.kind !== "importing");
  const waitingPath = gate?.stage === "detecting" ? gate.videoPath : null;
  const heldPath = gate?.stage === "looking" ? gate.videoPath : null;
  const detections = useDetections(backend, waitingPath !== null ? [waitingPath] : importPath === "" ? [] : [importPath], heldPath);
  const found = importPath === "" ? undefined : detections.get(importPath);
  /* what the picker shows: the pick made by hand, else what was clearly heard in the typed video */
  const shownSource = picked ?? (isDetection(found) ? sureLanguage(found, languageSet.unavailable) : null);
  /* with no video language every subtitle language is offered */
  const target = targetFor(languageSet, shownSource ?? "", wantedTarget);

  const verdict = gate !== null && waitingPath !== null ? judge(gate.picked, heardOf(detections, waitingPath), languageSet.unavailable, t) : null;
  const settleGate = useCallback(
    (waited: Gate, lang: SourceLang, detected: boolean, keep: boolean) =>
      void startImport(waited.videoPath, waited.prefer, { kind: "settled", source: pickedSource(lang, keep), detected }, waited.wanted, waited.terms),
    [startImport],
  );
  const cancelGate = () => {
    importTurn.current += 1;
    setGate(null);
  };
  useEffect(() => {
    if (gate !== null && verdict?.kind === "go") settleGate(gate, verdict.lang, verdict.detected, gate.keepScript);
  }, [gate, verdict, settleGate]);

  const screenKind = screen.kind;
  const playingId = screen.kind === "playing" ? screen.projectId : null;
  const playingLang = screen.kind === "playing" ? screen.lang : null;
  useEffect(() => {
    if (playingId !== null && playingLang !== null) rememberShown(playingId, playingLang);
  }, [playingId, playingLang]);
  const termLibrary = useTermLists(backend, screenKind);
  const [importTerms, setImportTerms] = useLastChoice(termLibrary.lists);
  const termsFailed = useCallback((projectId: string, error: unknown) => sayFailed(projectId, "terms.pick.saveFailed", error), [sayFailed]);
  const projectTerms = useProjectTerms(backend, playingId, termsFailed);
  /** Reads the cues of `lang` again after the backend changed them (a correction, an undo), which resets the editor over them. */
  const refreshCues = useCallback(
    async (lang: string) => {
      if (!backend || playingId === null) return;
      const projectId = playingId;
      const seen = ++cuesReplaced.current;
      try {
        const loaded = await load(backend, projectId, lang);
        if (cuesReplaced.current !== seen) return;
        setScreen((s) => (s.kind === "playing" && s.projectId === projectId && s.lang === lang ? { ...s, loaded } : s));
      } catch (e) {
        if (cuesReplaced.current === seen) sayFailed(projectId, "app.switchLanguageFailed", e);
      }
    },
    [backend, playingId, load, sayFailed],
  );
  const termFix = useTermFix(backend, playingId, playingLang, refreshCues);
  const termsBusy = (projectId: string): string | null => (termFix.run !== null && projectId === playingId ? t("terms.busy") : null);
  const manageTerms = () => setScreen({ kind: "settings", section: "terms" });
  /* a put back asked from the player is about the video on screen, so it goes when the play queue moves on */
  useEffect(() => {
    if (playingId !== null) setAsking((a) => (a?.kind === "putBack" && a.projectId !== playingId ? null : a));
  }, [playingId]);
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
        setPicked((made) => usableSource(made, set.unavailable));
        setLanguageNames(new Map(set.languages.map((l) => [l.code, languageName(locale, l)])));
        setQueue((q) => pruned(q, new Set(found.items.map((i) => i.id))));
        for (const item of found.items) if (item.rerunJob !== null) find(item.id, item.videoPath, item.rerunJob);
        if (firstLook.current && found.running && importTurn.current === 0) void followRunning(found.running);
        firstLook.current = false;
      },
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [backend, screenKind, playingId, queueStates, libraryTick, running?.jobId, find, followRunning, t, locale]);

  useDrops(
    backend !== null,
    (paths) => {
      const [first] = paths;
      /* the guess about a typed path says nothing about a dropped one */
      const into = targetFor(languageSet, picked ?? "", wantedTarget);
      if (first && paths.length === 1 && classifyPath(first) === "file") void startImport(first, null, { kind: "pick", lang: picked, keepScript: keepScript && picked === CHINESE }, into, importTerms);
      else if (paths.length > 0) setAdding(rowsFor(paths, [into], picked));
    },
    setDropping,
  );

  const playItem = useCallback(
    (item: LibraryItem) => {
      setListPlay(null);
      void startImport(item.videoPath);
    },
    [startImport],
  );
  const listFailed = useCallback((reason: Said) => showToast({ text: t("playlist.failed", { reason: word(reason, locale) }), error: true }), [showToast, t, locale]);
  /* read again after each read of the library, which follows the queue filling a list and a deletion emptying one */
  const playlists = usePlaylists(backend, projects, listFailed);
  const { opened } = playlists;
  const playFromList = useCallback(
    (listId: string, item: LibraryItem) => {
      setListPlay({ listId, projectId: item.id });
      opened(listId, item.id);
      void startImport(item.videoPath);
    },
    [opened, startImport],
  );

  /** The end of a rerun: the player reads the project again, or a message says what happened. */
  const settle = useCallback(
    async (b: Backend, { jobId, projectId, videoPath, view }: Running) => {
      const disconnected = view.kind === "failed" && view.disconnected === true;
      const message =
        view.kind === "done"
          ? t("rerun.done")
          : view.kind === "failed"
            ? disconnected
              ? t("errors.backendLost")
              : t("rerun.failed", { reason: explain(view.error, locale).message })
            : t("rerun.cancelled");
      /* a lost connection does not say that the job ended, so opening the video again follows it again */
      if (disconnected) {
        ended.delete(jobId);
        lost.add(jobId);
      }
      const now = screenRef.current;
      if (now.kind === "playing" && now.projectId === projectId) {
        /* nothing is known about the files then, so no cue stays where it can be saved */
        if (disconnected) setScreen({ kind: "idle", error: { processing: true, reason: null } });
        else await reload(b, videoPath, projectId, message);
      } else {
        const open = now.kind === "importing" ? undefined : { label: t("rerun.open"), run: () => void startImport(videoPath) };
        showToast({ text: t("rerun.toast", { video: fileName(videoPath), message }), error: view.kind === "failed", action: open });
      }
      forget(jobId);
      setLibraryTick((n) => n + 1);
    },
    [reload, startImport, showToast, forget, ended, lost, t, locale],
  );
  useEffect(() => {
    if (!backend || !running || !hasEnded(running.view) || ended.has(running.jobId)) return;
    ended.add(running.jobId);
    void settle(backend, running);
  }, [backend, running, ended, settle]);

  const batchRuns = useCallback((projectId: string) => batch.items.some((i) => i.projectId === projectId && i.state === "running"), [batch.items]);
  /** Why nothing may replace the subtitles of a project now, or null. */
  const replaceBlocked = (projectId: string): string | null => {
    if (running?.projectId === projectId) return t("rerun.busyThis");
    return batchRuns(projectId) ? t("rerun.busyBatch") : null;
  };
  /** One rerun at a time, so another video's rerun blocks a new one too. */
  const rerunBlocked = (projectId: string): string | null =>
    termsBusy(projectId) ?? (running && running.projectId !== projectId ? t("rerun.busyElsewhere") : replaceBlocked(projectId));

  /** A part is recognized again with the same video and models, so whatever holds the whole rerun holds it too, and a missing video. */
  const redoBlocked = (projectId: string): string | null =>
    library.find((i) => i.id === projectId)?.exists === false ? t("redoRange.missing") : rerunBlocked(projectId);

  const startedRerun = (asked: Asking, jobId: string) => {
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
      sayFailed(projectId, "rerun.dismissFailed", e);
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

  /* the library read after it finds a rerun that the dialog did not learn of */
  const closeAsking = () => {
    setAsking(null);
    setLibraryTick((n) => n + 1);
  };
  const closeDelete = () => {
    setDeleting(null);
    setLibraryTick((n) => n + 1);
  };
  /** The player lets go of the video before its data is deleted. */
  const leaveDeleted = (projectId: string) => {
    const now = screenRef.current;
    if (now.kind === "playing" && now.projectId === projectId) flushSync(() => setScreen({ kind: "idle" }));
  };
  const deleted = (item: { readonly id: string; readonly title: string }, unfinished: Said | null) => {
    setQueue((q) => dequeue(q, item.id));
    showToast(unfinished ? { text: word(unfinished, locale), error: true } : { text: t("libraryDelete.done", { video: item.title }) });
    closeDelete();
  };
  const resumeItem = useCallback((item: UnfinishedItem) => void startImport(item.videoPath, null, null, item.target), [startImport]);
  const playingList = listPlay !== null && listPlay.projectId === playingId ? (playlists.lists.find((l) => l.id === listPlay.listId) ?? null) : null;
  /** The video one step away: in the playlist it was opened from, else in the play queue. */
  const besideVideo = (dir: 1 | -1): LibraryItem | null =>
    playingList && playingId ? stepInList(playingList, library, playingId, dir) : (library.find((i) => i.id === neighbour(queue, dir)) ?? null);
  const stepVideo = (dir: 1 | -1) => {
    const item = besideVideo(dir);
    if (item && playingList) playFromList(playingList.id, item);
    else if (item) playItem(item);
  };
  const patchSettings = useCallback((patch: Partial<typeof settings>) => setSettings((s) => ({ ...s, ...patch })), []);
  const libraryView = backend && (
    <Library
      backend={backend}
      items={library}
      unfinished={projects.unfinished}
      unreadable={projects.unreadable}
      onDelete={setDeleting}
      onResume={resumeItem}
      queue={queue}
      currentId={playingId}
      names={languageNames}
      onPlay={playItem}
      onEnqueue={(id) => setQueue((q) => enqueue(q, id))}
      onDequeue={(id) => setQueue((q) => dequeue(q, id))}
      onQueueAll={() => setQueue((q) => library.reduce((acc, i) => enqueue(acc, i.id), q))}
      playlists={{ playlists, open: openList, onOpen: setOpenList, onPlay: playFromList, onAddTo: setAddingTo }}
      rerun={{
        running,
        blocked: (item) => (item.exists ? rerunBlocked(item.id) : t("player.lib.missing")),
        onRerun: (item) => setAsking({ kind: "rerun", projectId: item.id, videoPath: item.videoPath }),
      }}
    />
  );

  const experimentalPick = screen.kind !== "playing" && isExperimentalTarget(languageSet, shownSource ?? "", target);
  const playingScreen = screen.kind === "playing" ? screen : null;
  const batchRunsThis = playingScreen !== null && batchRuns(playingScreen.projectId);
  const runningHere = playingScreen !== null && running?.projectId === playingScreen.projectId ? running : null;
  const addBlocked = runningHere ? t("rerun.busyThis") : playingScreen && termsBusy(playingScreen.projectId) ? t("terms.busy") : batchRunsThis ? t("app.addTargetBlocked") : null;
  const ask = (kind: Asking["kind"]) => {
    if (playingScreen) setAsking({ kind, projectId: playingScreen.projectId, videoPath: playingScreen.videoPath });
  };
  const askRerun = () => ask("rerun");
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
      onSettings={() => setScreen({ kind: "settings" })}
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
    const text = finishedText(c, t);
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
            sourceLang={shownSource}
            unavailable={languageSet.unavailable}
            onSourceLang={setPicked}
            targets={targetsOf(languageSet, shownSource ?? "")}
            target={target}
            onTarget={setWantedTarget}
            withPicker={screen.kind !== "playing"}
            onImport={(p) => void startImport(p, null, { kind: "pick", lang: picked, keepScript: keepScript && shownSource === CHINESE }, target, importTerms)}
            termPick={
              <TermListPick backend={backend} library={termLibrary} choice={importTerms} onChange={setImportTerms} targets={[target]} onManage={manageTerms} />
            }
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
          sourceLang={shownSource}
          unavailable={languageSet.unavailable}
          onSourceLang={setPicked}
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
        {backend && screen.kind === "settings" && <SettingsPage key={screen.section ?? ""} backend={backend} updates={updates} initial={screen.section} termsEditor={termsEditor} />}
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
            {library.length + projects.unfinished.length + projects.unreadable.length > 0 && <div className="home-library">{libraryView}</div>}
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
            summaryBlocked={runningHere ? t("rerun.busyThis") : termsBusy(screen.projectId) ? t("terms.busy") : batchRunsThis ? t("app.summaryBlocked") : null}
            locked={runningHere ? t("rerun.locked") : termFix.run ? t("terms.locked") : null}
            notices={
              <SideRecognition
                state={screen.recognition}
                running={runningHere}
                sourceLang={screen.source.lang}
                languages={languageSet}
                rerunBlocked={rerunBlocked(screen.projectId)}
                putBackBlocked={termsBusy(screen.projectId) ?? replaceBlocked(screen.projectId)}
                onRerun={askRerun}
                onPutBack={() => ask("putBack")}
                onDismiss={() => void dismissOlder(screen.projectId)}
                onCancel={cancelRerun}
              />
            }
            langTools={
              <>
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
                <button
                  type="button"
                  className="ghost icon-button"
                  data-testid="redo-range-open"
                  title={redoBlocked(screen.projectId) ?? t("redoRange.action")}
                  aria-label={t("redoRange.action")}
                  disabled={redoBlocked(screen.projectId) !== null}
                  onClick={() => setRedoRequest((n) => n + 1)}
                >
                  <AudioWaveform className="icon" aria-hidden />
                </button>
                <TermTools
                  backend={backend}
                  library={termLibrary}
                  terms={projectTerms}
                  lang={screen.lang}
                  fix={termFix}
                  blocked={replaceBlocked(screen.projectId)}
                  onManage={manageTerms}
                />
              </>
            }
            terms={({ cues, seek }) => <TermFixView backend={backend} fix={termFix} cues={cues} onSeek={seek} />}
            failures={screen.failedCues[screen.lang]}
            loaded={screen.loaded}
            notice={screen.notice}
            playback={screen.playback}
            hasPrevVideo={besideVideo(-1) !== null}
            hasNextVideo={besideVideo(1) !== null}
            onStep={stepVideo}
            onSettings={patchSettings}
            library={libraryView}
            batch={batchView}
            batchBadge={badge}
            batchRequest={batchRequest}
            redoRange={{
              blocked: redoBlocked(screen.projectId),
              request: redoRequest,
              onChanged: () => void reload(backend, screen.videoPath, screen.projectId, null),
            }}
          />
        )}
      </main>
      {adding && backend && (
        <AddDialog
          backend={backend}
          languages={languageSet}
          initial={adding}
          initialKeepScript={keepScript}
          processed={new Map(library.map((i) => [pathKey(i.videoPath), i.sourceLang]))}
          playlists={playlists}
          onClose={() => setAdding(null)}
          onManageTerms={() => {
            setAdding(null);
            manageTerms();
          }}
          onAdded={(n) => {
            if (n === 0) return;
            if (adding.some((row) => row.source !== null)) setPicked(null);
            showToast({ text: plural("queue.added", n), action: { label: t("queue.view"), run: showQueue } });
          }}
        />
      )}
      {addingTo && <AddToList item={addingTo} playlists={playlists} onClose={() => setAddingTo(null)} />}
      {gate !== null && (gate.stage === "choosing" || (verdict !== null && verdict.kind !== "go")) && (
        <LanguageGate
          key={gate.videoPath}
          videoName={fileName(gate.videoPath)}
          verdict={verdict?.kind === "go" ? null : verdict}
          picked={gate.picked}
          unavailable={languageSet.unavailable}
          keepScript={gate.keepScript}
          onCancel={cancelGate}
          onChoose={() => setGate({ ...gate, stage: "choosing" })}
          onStart={(lang, detected, keep) => settleGate(gate, lang, detected, keep)}
        />
      )}
      {backend && running && <RerunFollower key={running.jobId} backend={backend} jobId={running.jobId} onView={report} />}
      {backend && asking?.kind === "rerun" && (
        <RerunDialog
          backend={backend}
          projectId={asking.projectId}
          videoName={fileName(asking.videoPath)}
          languages={languageSet}
          onClose={(unsure) => {
            closeAsking();
            if (unsure) void reload(backend, asking.videoPath, asking.projectId, null);
          }}
          onStarted={(jobId) => startedRerun(asking, jobId)}
        />
      )}
      {backend && asking?.kind === "putBack" && (
        <PutBackDialog
          backend={backend}
          projectId={asking.projectId}
          videoName={fileName(asking.videoPath)}
          languages={languageSet}
          onClose={closeAsking}
          onDone={async () => {
            await reload(backend, asking.videoPath, asking.projectId, t("rerun.putBack.done"));
            closeAsking();
          }}
          onRefused={() => reload(backend, asking.videoPath, asking.projectId, null)}
        />
      )}
      {backend && deleting && (
        <DeleteDialog
          backend={backend}
          projectId={deleting.id}
          title={deleting.title}
          languages={languageSet}
          onClose={closeDelete}
          onDeleting={() => leaveDeleted(deleting.id)}
          onDeleted={(unfinished) => deleted(deleting, unfinished)}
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
