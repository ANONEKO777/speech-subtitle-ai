import { ArrowLeft, Download, FileDown, FilePlus, FileUp, Save, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { pickTextFile, saveExport } from "../api/backend";
import { type Backend, type LanguageInfo, fetchLanguageSet } from "../api/client";
import {
  type ExportFormat,
  type TermList,
  createTermList,
  deleteTermList,
  exportTermList,
  fetchTermLists,
  importTermList,
  saveTermList,
} from "../api/termLists";
import { useT } from "../i18n/I18nProvider";
import { languageName } from "../i18n/languageName";
import { type Said, said, word } from "../i18n/notice";
import { type ListDraft, blankDraft, draftOf, problemsOf, bodyOf } from "./draft";
import { ListEditor } from "./ListEditor";
import { fileNameFor, flaggedRows, problemText } from "./problemText";
import { LISTS_VIEW, type TermsEditor, type TermsView, editing, isUnsaved, useTermsEditor } from "./useTermsEditor";

type Status = { readonly text: string } | null;

/** The most problems listed at once. */
const SHOWN = 5;

/** `editor` is where the draft lives when the window keeps it past this section, which is how the settings page calls it. */
export function TermsSection({ backend, editor }: { backend: Backend; editor?: TermsEditor }) {
  const { t, plural, locale } = useT();
  const [lists, setLists] = useState<readonly TermList[] | null>(null);
  const [languages, setLanguages] = useState<readonly LanguageInfo[]>([]);
  const [defaultLang, setDefaultLang] = useState("zh-TW");
  const own = useTermsEditor();
  const { view, setView } = editor ?? own;
  const [error, setError] = useState<Said | null>(null);
  const [status, setStatus] = useState<Status>(null);
  const [attempted, setAttempted] = useState(false);
  const [confirm, setConfirm] = useState<"delete" | "discard" | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    Promise.all([fetchTermLists(backend), fetchLanguageSet(backend, t).catch(() => null)]).then(
      ([found, set]) => {
        if (!alive) return;
        setLists(found);
        if (set) {
          setLanguages(set.languages);
          setDefaultLang(set.defaultCode);
        }
      },
      (e: unknown) => alive && setError(said(e)),
    );
    return () => {
      alive = false;
    };
  }, [backend, t]);

  const update = useCallback((change: (draft: ListDraft) => ListDraft) => {
    setView((v) => (v.kind === "edit" ? { ...v, draft: change(v.draft) } : v));
  }, [setView]);

  const draft = view.kind === "edit" ? view.draft : null;
  const others = useMemo(() => (lists ?? []).filter((l) => view.kind !== "edit" || l.id !== view.id).map((l) => l.name), [lists, view]);
  const problems = useMemo(() => (draft ? problemsOf(draft, others) : []), [draft, others]);
  const dirty = isUnsaved(view);
  const unsaved = useRef(dirty);
  unsaved.current = dirty;
  useEffect(
    () => () => {
      if (!unsaved.current) setView(LISTS_VIEW);
    },
    [setView],
  );

  const open = (next: TermsView) => {
    setView(next);
    setError(null);
    setStatus(null);
    setAttempted(false);
    setConfirm(null);
  };
  const failed = (e: unknown) => {
    setError(said(e));
    setStatus(null);
  };

  async function save() {
    if (view.kind !== "edit") return;
    if (problems.length > 0) {
      setAttempted(true);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const body = bodyOf(view.draft);
      const saved = view.id === null ? await createTermList(backend, body) : await saveTermList(backend, view.id, body);
      setLists((all) => (all ?? []).some((l) => l.id === saved.id) ? (all ?? []).map((l) => (l.id === saved.id ? saved : l)) : [...(all ?? []), saved]);
      setView(editing(saved.id, draftOf(saved)));
      setAttempted(false);
      setStatus({ text: t("terms.saved", { name: saved.name }) });
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (view.kind !== "edit" || view.id === null) return;
    const id = view.id;
    const name = lists?.find((l) => l.id === id)?.name ?? view.draft.name;
    setBusy(true);
    try {
      await deleteTermList(backend, id);
      setLists((all) => (all ?? []).filter((l) => l.id !== id));
      open(LISTS_VIEW);
      setStatus({ text: t("terms.deleted", { name }) });
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }

  async function importFile() {
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      const file = await pickTextFile(t("terms.fileFilter"));
      if (!file) return;
      const made = await importTermList(backend, file.text, file.name.trim() === "" ? t("terms.import.name") : file.name);
      setLists(await fetchTermLists(backend).catch(() => [...(lists ?? []), made]));
      open(editing(made.id, draftOf(made)));
      setStatus({ text: plural("terms.imported", made.entries.length, { name: made.name }) });
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }

  async function exportAs(format: ExportFormat) {
    if (view.kind !== "edit" || view.id === null) return;
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      const text = await exportTermList(backend, view.id, format);
      const path = await saveExport(fileNameFor(view.draft.name, format), text);
      if (path) setStatus({ text: t("terms.exported", { path }) });
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }

  const back = () => {
    if (dirty && confirm !== "discard") setConfirm("discard");
    else open(LISTS_VIEW);
  };
  const shownProblems = attempted ? problems : [];

  return (
    <section className="panel terms-section" data-testid="terms-section" aria-labelledby="terms-title">
      <div className="panel-head">
        <div>
          <h2 id="terms-title">{t("terms.title")}</h2>
          <p className="muted">{t("terms.hint")}</p>
        </div>
      </div>
      {error && (
        <p className="note bad" role="alert" data-testid="terms-error">
          {word(error, locale)}
        </p>
      )}
      {status && (
        <p className="note ok" role="status" data-testid="terms-status">
          {status.text}
        </p>
      )}
      {view.kind === "lists" ? (
        <div className="card manage-card terms-lists">
          <div className="terms-bar">
            <button type="button" className="primary" data-testid="terms-new" disabled={busy || lists === null} onClick={() => open(editing(null, blankDraft([defaultLang])))}>
              <FilePlus className="icon" aria-hidden />
              {t("terms.new")}
            </button>
            <button type="button" data-testid="terms-import" disabled={busy || lists === null} title={t("terms.import.title")} onClick={() => void importFile()}>
              <FileUp className="icon" aria-hidden />
              {t("terms.import")}
            </button>
          </div>
          {lists === null && !error && <p className="muted">{t("terms.loading")}</p>}
          {lists !== null && lists.length === 0 && <p className="muted terms-empty" data-testid="terms-empty">{t("terms.none")}</p>}
          {lists !== null && lists.length > 0 && (
            <ul className="terms-list-items">
              {lists.map((list) => (
                <li key={list.id}>
                  <button type="button" className="terms-list-item" data-testid={`terms-list-${list.id}`} onClick={() => open(editing(list.id, draftOf(list)))}>
                    <span className="terms-list-name">{list.name}</span>
                    <span className="terms-list-meta">
                      {plural("terms.count", list.entries.length)}
                      {list.langs.length > 0 && ` · ${list.langs.map((code) => languageName(locale, languages.find((l) => l.code === code) ?? { code })).join(", ")}`}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <div className="card manage-card terms-edit">
          <div className="terms-bar">
            <button type="button" className="ghost" data-testid="terms-back" onClick={back}>
              <ArrowLeft className="icon" aria-hidden />
              {t("terms.back")}
            </button>
            <label className="terms-name-field">
              <span className="field-label">{t("terms.name")}</span>
              <input
                className="text-input"
                data-testid="terms-name"
                value={view.draft.name}
                aria-invalid={shownProblems.some((p) => p.code.startsWith("name")) || undefined}
                placeholder={t("terms.name.placeholder")}
                onChange={(e) => update((d) => ({ ...d, name: e.target.value }))}
              />
            </label>
          </div>
          <div className="terms-bar">
            <button type="button" className="primary" data-testid="terms-save" disabled={busy || (!dirty && view.id !== null)} onClick={() => void save()}>
              <Save className="icon" aria-hidden />
              {t("terms.save")}
            </button>
            {view.id !== null && (
              <>
                <button type="button" data-testid="terms-export-csv" disabled={busy || dirty} title={dirty ? t("terms.export.saveFirst") : t("terms.export.csvTitle")} onClick={() => void exportAs("csv")}>
                  <FileDown className="icon" aria-hidden />
                  {t("terms.export.csv")}
                </button>
                <button type="button" data-testid="terms-export-json" disabled={busy || dirty} title={dirty ? t("terms.export.saveFirst") : t("terms.export.jsonTitle")} onClick={() => void exportAs("json")}>
                  <Download className="icon" aria-hidden />
                  {t("terms.export.json")}
                </button>
                <span className="spacer" />
                <button type="button" className="danger" data-testid="terms-delete" disabled={busy} onClick={() => setConfirm("delete")}>
                  <Trash2 className="icon" aria-hidden />
                  {t("terms.delete")}
                </button>
              </>
            )}
          </div>
          {confirm === "delete" && (
            <div className="note warn terms-confirm" role="alertdialog" aria-label={t("terms.delete.aria")} data-testid="terms-delete-confirm">
              <span>{t("terms.delete.ask", { name: lists?.find((l) => l.id === view.id)?.name ?? view.draft.name })}</span>
              <button type="button" className="danger" data-testid="terms-delete-yes" disabled={busy} onClick={() => void remove()}>
                {t("terms.delete.yes")}
              </button>
              <button type="button" className="ghost" onClick={() => setConfirm(null)}>
                {t("common.cancel")}
              </button>
            </div>
          )}
          {confirm === "discard" && (
            <div className="note warn terms-confirm" role="alertdialog" aria-label={t("terms.discard.aria")} data-testid="terms-discard-confirm">
              <span>{t("terms.discard.ask")}</span>
              <button type="button" className="danger" data-testid="terms-discard-yes" onClick={() => open(LISTS_VIEW)}>
                {t("terms.discard.yes")}
              </button>
              <button type="button" className="ghost" onClick={() => setConfirm(null)}>
                {t("terms.discard.keep")}
              </button>
            </div>
          )}
          {shownProblems.length > 0 && (
            <ul className="note bad terms-problems" role="alert" data-testid="terms-problems">
              {shownProblems.slice(0, SHOWN).map((p, i) => (
                <li key={`${p.code}-${"row" in p ? p.row : ""}-${i}`}>{problemText(p, t)}</li>
              ))}
              {shownProblems.length > SHOWN && <li>{t("terms.err.more", { n: shownProblems.length - SHOWN })}</li>}
            </ul>
          )}
          <ListEditor draft={view.draft} update={update} languages={languages} flagged={flaggedRows(shownProblems)} />
        </div>
      )}
    </section>
  );
}
