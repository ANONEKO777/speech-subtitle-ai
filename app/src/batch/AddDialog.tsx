import { FileVideo, Folder, FolderOpen, ListPlus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { pickFolder, pickVideos } from "../api/backend";
import type { Backend, LanguageSet } from "../api/client";
import { type Detected, type Verdict, askReason, detectLine, isDetection, judge, switchLabel } from "../api/detect";
import { CHINESE, type SourceLang, type Unavailable, offered, sourceNote } from "../api/sourceLang";
import { isExperimentalTarget, targetsFor, targetsOf } from "../api/targets";
import { useT } from "../i18n/I18nProvider";
import { SourceOptions } from "../import/ImportPanel";
import { KeepScript } from "../import/KeepScript";
import { heardOf, useDetections } from "../import/useDetections";
import { useHold } from "../rerun/useHold";
import { useModalKeys } from "../rerun/useModalKeys";
import { type AddEntry, type Skipped, addToQueue } from "./api";
import { baseName, classifyPath } from "./paths";
import { TargetChoice } from "./TargetChoice";
import { type Said, said, word } from "../i18n/notice";
import { TermListPick } from "../terms/TermListPick";
import { useLastChoice } from "../terms/useChoice";
import { useTermLists } from "../terms/useTermLists";
import { type After, AfterChoice, NO_LIST, afterReady } from "../playlists/AfterChoice";
import type { Playlists } from "../playlists/usePlaylists";

/** A video or a folder waiting to be queued. */
export interface Draft {
  readonly path: string;
  readonly langs: readonly string[];
  /** The video language picked by hand, or null. */
  readonly source: SourceLang | null;
  readonly folder?: { readonly recursive: boolean };
}

interface Row extends Draft {
  readonly key: string;
}

/** Where a row stands: what its video language is, or why it has none yet. */
interface Standing {
  readonly row: Row;
  /** The video was processed before and keeps its language. */
  readonly processed: boolean;
  readonly found: Detected | undefined;
  readonly verdict: Verdict;
  readonly source: SourceLang | null;
}

/** Two spellings of one file give one key: the file systems of Windows and the Mac ignore case. */
export const pathKey = (path: string): string => path.replace(/\\/g, "/").toLowerCase();

export const rowsFor = (paths: readonly string[], langs: readonly string[], source: SourceLang | null): Draft[] =>
  paths.map((path) =>
    classifyPath(path) === "folder" ? { path, langs, source, folder: { recursive: true } } : { path, langs, source },
  );

interface Props {
  readonly backend: Backend;
  readonly languages: LanguageSet;
  readonly initial: readonly Draft[];
  /** The videos that already have subtitles, by `pathKey`, each with its video language. */
  readonly processed?: ReadonlyMap<string, string>;
  /** The character switch as it stands under the toolbar. */
  readonly initialKeepScript?: boolean;
  readonly onClose: () => void;
  readonly onAdded: (count: number) => void;
  /** Opens the settings page of the term lists, which closes this dialog. */
  readonly onManageTerms?: () => void;
  /** The playlists a batch can fill. Without them the dialog offers none. */
  readonly playlists?: Playlists;
}

function SourceSelect({ value, unavailable, onChange, label, testid, disabled, invalid }: {
  value: SourceLang | null;
  unavailable: Unavailable;
  onChange: (code: SourceLang | null) => void;
  label: string;
  testid: string;
  disabled?: boolean;
  invalid?: boolean;
}) {
  const { t } = useT();
  return (
    <select className="lang-select" data-testid={testid} aria-label={label} aria-invalid={invalid || undefined} value={value ?? ""} disabled={disabled} onChange={(e) => onChange(offered(e.target.value))}>
      <option value="">{t("source.auto")}</option>
      <SourceOptions unavailable={unavailable} />
    </select>
  );
}

function RowDetect({ standing, onSwitch }: { standing: Standing; onSwitch: (code: SourceLang) => void }) {
  const { t } = useT();
  const { row, found, verdict, processed } = standing;
  if (processed) return <span className="add-detect">{t("batch.keepsLanguage")}</span>;
  if (found === "running") return <span className="add-detect" data-testid="add-row-detect" data-state="running">{t("detect.running")}</span>;
  const heard = isDetection(found) ? found : null;
  const asked = verdict.kind === "ask" ? (row.folder ? t("detect.folder") : askReason(verdict.found, t)) : null;
  const line = asked ?? (heard && detectLine(heard, t));
  if (!line) return null;
  const hint = verdict.kind === "differs" ? verdict.hint : null;
  return (
    <span className="add-detect">
      <span data-testid="add-row-detect" data-state="done" data-detected={heard?.detected ?? ""}>
        {line}
      </span>
      {hint && (
        <span className="add-detect-hint" data-testid="add-row-hint">
          {hint.text}
          <button type="button" data-testid="add-row-switch" onClick={() => onSwitch(hint.switchTo)}>
            {switchLabel(hint.switchTo, t)}
          </button>
        </span>
      )}
    </span>
  );
}

const NOTHING: ReadonlyMap<string, string> = new Map();
const NOTHING_TO_DO = () => undefined;

export function AddDialog({ backend, languages, initial, processed = NOTHING, initialKeepScript = false, onClose, onAdded, onManageTerms, playlists }: Props) {
  const [after, setAfter] = useState<After>(NO_LIST);
  const { t, locale } = useT();
  const [defaultSource, setDefaultSource] = useState<SourceLang | null>(initial[0]?.source ?? null);
  const [defaultLangs, setDefaultLangs] = useState<readonly string[]>(() =>
    targetsFor(languages, initial[0]?.source ?? "", initial[0]?.langs ?? [languages.defaultCode]),
  );
  const [seq, setSeq] = useState(initial.length);
  const [keepScript, setKeepScript] = useState(initialKeepScript);
  const [rows, setRows] = useState<readonly Row[]>(() => initial.map((e, i) => ({ ...e, key: `r${i}` })));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Said | null>(null);
  const [skipped, setSkipped] = useState<readonly Skipped[]>([]);
  /** The person was told once that a pick differs from what was heard. */
  const [warned, setWarned] = useState(false);
  const termLibrary = useTermLists(backend, 0, true);
  const [terms, setTerms] = useLastChoice(termLibrary.lists);
  const { hold, held } = useHold();
  const root = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const keys = useModalKeys({ root, first: cancel, busy, onClose });
  /* a removed row or a disabled button drops the focus to the page, where Escape is not heard */
  useEffect(() => {
    if (document.activeElement === document.body) root.current?.focus();
  });

  const earlier = (row: Row): SourceLang | null => (row.folder ? null : offered(processed.get(pathKey(row.path))));
  const book = useDetections(
    backend,
    rows.filter((r) => !r.folder && earlier(r) === null).map((r) => r.path),
  );
  const standings = rows.map((row): Standing => {
    const kept = earlier(row);
    if (kept !== null) return { row, processed: true, found: undefined, verdict: { kind: "go", lang: kept, detected: false }, source: kept };
    const found = row.folder ? "failed" : heardOf(book, row.path);
    const verdict = judge(row.source, found, languages.unavailable, t);
    return { row, processed: false, found, verdict, source: row.source ?? (verdict.kind === "go" ? verdict.lang : null) };
  });
  /** The subtitle languages of every video asked for, which decide the terms the lists word differently. */
  const askedLangs = [...new Set(rows.length === 0 ? defaultLangs : standings.flatMap((s) => targetsFor(languages, s.source ?? "", s.row.langs)))];
  const asking = standings.some((s) => s.verdict.kind === "ask");
  const waiting = standings.filter((s) => s.verdict.kind === "wait");
  const differing = standings.some((s) => s.verdict.kind === "differs");
  /* a row with a pick of its own need not wait to hear whether the video disagrees */
  const ready = rows.length > 0 && !asking && waiting.every((s) => s.row.source !== null) && afterReady(after, playlists?.lists ?? []);

  const spoken = [defaultSource, ...standings.map((s) => s.source)].flatMap((code) => code ?? []);
  const hasChinese = spoken.includes(CHINESE);
  const notes = [
    ...new Set(spoken.flatMap((code) => sourceNote(code, t) ?? [])),
    ...(standings.some((s) => s.row.langs.some((code) => isExperimentalTarget(languages, s.source ?? "", code)))
      ? [t("targets.experimentalHint")]
      : []),
  ];

  const append = (entries: readonly Draft[]) => {
    setRows((r) => {
      const have = new Set(r.map((x) => x.path));
      const fresh = entries.filter((e) => !have.has(e.path));
      return [...r, ...fresh.map((e, i) => ({ ...e, key: `r${seq + i}` }))];
    });
    setSeq((n) => n + entries.length);
  };
  const patch = (key: string, p: Partial<Row>) => setRows((r) => r.map((x) => (x.key === key ? { ...x, ...p } : x)));
  const setSource = (row: Row, source: SourceLang | null) => patch(row.key, { source });

  async function addFiles() {
    append((await pickVideos(t("shell.mediaFilter"))).map((path) => ({ path, langs: defaultLangs, source: defaultSource })));
  }
  async function addFolder() {
    const path = await pickFolder();
    if (path) append([{ path, langs: defaultLangs, source: defaultSource, folder: { recursive: true } }]);
  }
  /** The id of the list the videos join. A new list is made first, and the choice then names it, so a second try does not make it again. */
  async function listOf(chosen: After): Promise<string | null> {
    if (chosen.kind !== "new" || !playlists) return chosen.kind === "list" ? chosen.id : null;
    const made = await playlists.create(chosen.name);
    setAfter({ kind: "list", id: made.id });
    return made.id;
  }
  async function submit() {
    if (held()) return;
    if (differing && !warned) {
      setWarned(true);
      hold();
      return;
    }
    const entries = standings.flatMap(({ row, source }): AddEntry[] =>
      source === null ? [] : [{ path: row.path, langs: targetsFor(languages, source, row.langs), source, ...(row.folder ? { folder: row.folder } : {}) }],
    );
    setBusy(true);
    setError(null);
    try {
      const listId = await listOf(after);
      const result = await addToQueue(backend, entries, keepScript, terms, listId);
      if (after.kind === "new" && listId && result.added === 0) {
        // Every file was skipped, so the list this dialog made would stay empty. A retry makes it again.
        playlists?.remove(listId);
        setAfter(after);
      }
      if (result.skipped.length === 0) {
        onAdded(result.added);
        onClose();
        return;
      }
      setSkipped(result.skipped);
      setRows([]);
      onAdded(result.added);
    } catch (e) {
      setError(said(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label={t("batch.addTitle")} data-testid="add-dialog" ref={root} tabIndex={-1} {...keys}>
      <div className="modal-card add-card">
        <div className="overlay-head">
          <ListPlus className="icon" aria-hidden />
          <h2>{t("batch.addTitle")}</h2>
          <button type="button" className="ghost icon-button" aria-label={t("common.close")} data-testid="add-close" onClick={onClose}>
            <X className="icon" aria-hidden />
          </button>
        </div>
        <div className="add-tools">
          <button type="button" data-testid="add-files" onClick={() => void addFiles()}>
            <FolderOpen className="icon" aria-hidden />
            {t("batch.pickFiles")}
          </button>
          <button type="button" data-testid="add-folder" onClick={() => void addFolder()}>
            <Folder className="icon" aria-hidden />
            {t("batch.pickFolder")}
          </button>
          <span className="spacer" />
          <label className="add-lang">
            <span>{t("import.source")}</span>
            <SourceSelect
              value={defaultSource}
              unavailable={languages.unavailable}
              onChange={(source) => {
                setDefaultSource(source);
                setDefaultLangs((l) => targetsFor(languages, source ?? "", l));
              }}
              label={t("batch.defaultSource")}
              testid="add-default-source"
            />
          </label>
          <label className="add-lang">
            <span>{t("import.targetAria")}</span>
            <TargetChoice
              targets={targetsOf(languages, defaultSource ?? "")}
              value={defaultLangs}
              onChange={setDefaultLangs}
              label={t("batch.defaultTarget")}
              testid="add-default-lang"
            />
          </label>
          <TermListPick backend={backend} library={termLibrary} choice={terms} onChange={setTerms} targets={askedLangs} onManage={onManageTerms ?? NOTHING_TO_DO} />
          <button
            type="button"
            data-testid="add-apply-all"
            disabled={rows.length === 0}
            onClick={() => setRows((r) => r.map((x) => ({ ...x, langs: defaultLangs, source: defaultSource })))}
          >
            {t("batch.applyAll")}
          </button>
        </div>
        {notes.length > 0 && (
          <p className="add-note" data-testid="add-source-note">
            {notes.join(" ")}
            {hasChinese && <> <KeepScript checked={keepScript} onChange={setKeepScript} /></>}
          </p>
        )}
        {rows.length === 0 ? (
          <p className="add-empty">{t("batch.addEmpty")}</p>
        ) : (
          <ul className="add-list" data-testid="add-list">
            {standings.map((standing) => {
              const { row, source } = standing;
              return (
              <li key={row.key} data-testid="add-row" data-language={standing.verdict.kind}>
                {row.folder ? <Folder className="icon" aria-hidden /> : <FileVideo className="icon" aria-hidden />}
                <span className="add-name" title={row.path}>
                  <b>{baseName(row.path) || row.path}</b>
                  <small>{row.path}</small>
                  <RowDetect standing={standing} onSwitch={(code) => setSource(row, code)} />
                </span>
                {row.folder && (
                  <label className="add-sub">
                    <input
                      type="checkbox"
                      checked={row.folder.recursive}
                      onChange={(e) => patch(row.key, { folder: { recursive: e.target.checked } })}
                    />
                    {t("batch.subfolders")}
                  </label>
                )}
                <SourceSelect
                  value={source}
                  unavailable={languages.unavailable}
                  onChange={(made) => setSource(row, made)}
                  label={t("import.source")}
                  testid="add-row-source"
                  disabled={standing.processed}
                  invalid={standing.verdict.kind === "ask"}
                />
                <TargetChoice
                  targets={targetsOf(languages, source ?? "")}
                  value={targetsFor(languages, source ?? "", row.langs)}
                  onChange={(langs) => patch(row.key, { langs })}
                  label={t("import.targetAria")}
                  testid="add-row-lang"
                />
                <button
                  type="button"
                  className="ghost icon-button"
                  aria-label={t("batch.action.remove")}
                  onClick={() => setRows((r) => r.filter((x) => x.key !== row.key))}
                >
                  <X className="icon" aria-hidden />
                </button>
              </li>
              );
            })}
          </ul>
        )}
        {rows.length > 0 && (asking || waiting.length > 0 || (warned && differing)) && (
          <p className="add-note" role="status" data-testid="add-language-status">
            {t(asking ? "batch.needsLanguage" : waiting.length > 0 ? "batch.detecting" : "batch.differs")}
          </p>
        )}
        {skipped.length > 0 && (
          <ul className="add-skipped" data-testid="add-skipped">
            {skipped.map((s) => (
              <li key={s.path}>
                <b>{baseName(s.path)}</b>
                {t("batch.skippedSep")}
                {word(s.reason, locale)}
              </li>
            ))}
          </ul>
        )}
        {error && (
          <p className="error" role="alert" data-testid="add-error">
            {word(error, locale)}
          </p>
        )}
        <div className="add-foot">
          {playlists && <AfterChoice lists={playlists.lists} value={after} onChange={setAfter} />}
          <button type="button" className="ghost" ref={cancel} onClick={onClose}>
            {skipped.length > 0 ? t("common.close") : t("common.cancel")}
          </button>
          <button type="button" className="primary" data-testid="add-submit" disabled={busy || !ready} onClick={() => void submit()}>
            <ListPlus className="icon" aria-hidden />
            {rows.length === 0
              ? t("batch.addTitle")
              : warned && differing
                ? t("batch.addAnyway")
                : ready && waiting.length > 0
                  ? t("batch.addNoWait")
                  : t("batch.addSubmitCount", { n: rows.length })}
          </button>
        </div>
      </div>
    </div>
  );
}
