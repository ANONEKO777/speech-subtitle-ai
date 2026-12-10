import { GripVertical, ListVideo, ListX, Pencil, Play, Plus, Trash2, TriangleAlert, X } from "lucide-react";
import { type DragEvent, type KeyboardEvent, type RefObject, useEffect, useRef, useState } from "react";
import type { Backend } from "../api/client";
import type { LibraryItem } from "../api/library";
import { useT } from "../i18n/I18nProvider";
import { Thumb } from "../player/Thumb";
import { playClock, resumeAt } from "../player/transport";
import { Dialog } from "../rerun/Dialog";
import type { Playlist } from "./api";
import { type EntryView, continueAt, entryTitle, entryViews, playable } from "./model";
import { NameForm } from "./NameForm";
import type { Playlists } from "./usePlaylists";
import "./playlists.css";

/** What the library needs to show the playlists and to fill them. */
export interface LibraryPlaylists {
  readonly playlists: Playlists;
  /** The list whose videos the library shows in place of all of them, or null. */
  readonly open: string | null;
  readonly onOpen: (id: string | null) => void;
  /** Plays a video of a list, with the list's next and previous videos around it. */
  readonly onPlay: (listId: string, item: LibraryItem) => void;
  readonly onAddTo: (item: LibraryItem) => void;
}

interface Props {
  readonly backend: Backend;
  readonly view: LibraryPlaylists;
  readonly items: readonly LibraryItem[];
  /** The project on screen, if any. */
  readonly currentId: string | null;
}

const otherNames = (lists: readonly Playlist[], id: string | null) => lists.filter((l) => l.id !== id).map((l) => l.name);

function Row({ view, at, total, list, p, drag }: { view: EntryView; at: number; total: number; list: Playlist; p: Props; drag: Drag }) {
  const { t } = useT();
  const title = entryTitle(view);
  const { item } = view;
  const resume = item !== null && resumeAt(item.positionS, item.durationS) > 0;
  const id = view.entry.projectId;
  return (
    <li
      data-testid={`pl-entry-${at + 1}`}
      data-project={id}
      data-current={id === p.currentId}
      data-last={id === list.last}
      data-missing={!playable(view)}
      data-drop={drag.dropAt === at ? "before" : drag.dropAt === at + 1 && at === total - 1 ? "after" : undefined}
      draggable
      onDragStart={(e) => drag.start(e, at)}
      onDragOver={(e) => drag.over(e, at)}
      onDrop={(e) => drag.drop(e)}
      onDragEnd={drag.end}
    >
      <button
        type="button"
        className="ghost icon-button pl-grip"
        data-testid={`pl-grip-${at + 1}`}
        title={t("playlist.move", { title })}
        aria-label={t("playlist.move", { title })}
        onKeyDown={(e) => drag.key(e, at)}
      >
        <GripVertical className="icon" aria-hidden />
      </button>
      <button type="button" className="pl-open" data-testid={`pl-play-${at + 1}`} disabled={!playable(view)} title={view.entry.videoPath} onClick={() => playable(view) && p.view.onPlay(list.id, view.item)}>
        <span className="num">{at + 1}</span>
        {item ? <Thumb backend={p.backend} id={item.id} /> : <span className="thumb" />}
        <span className="lib-meta">
          <span className="lib-title">{title}</span>
          <span className="lib-sub">
            {item && item.durationS > 0 && <span className="num">{playClock(item.durationS)}</span>}
            {!playable(view) && (
              <span className="lib-missing" data-testid={`pl-missing-${at + 1}`}>
                <TriangleAlert className="icon" aria-hidden />
                {t("player.lib.missing")}
              </span>
            )}
          </span>
          {resume && (
            <span className="lib-progress" title={t("player.lib.stoppedAt", { time: playClock(item.positionS) })}>
              <span style={{ width: `${(item.positionS / item.durationS) * 100}%` }} />
            </span>
          )}
        </span>
      </button>
      <button type="button" className="ghost icon-button" data-testid={`pl-remove-${at + 1}`} title={t("playlist.remove")} aria-label={t("playlist.remove")} onClick={() => p.view.playlists.drop(list.id, id)}>
        <ListX className="icon" aria-hidden />
      </button>
    </li>
  );
}

interface Drag {
  /** Where a dragged video would land, as an index of the list before the move. */
  readonly dropAt: number | null;
  readonly start: (e: DragEvent, at: number) => void;
  readonly over: (e: DragEvent, at: number) => void;
  readonly drop: (e: DragEvent) => void;
  readonly end: () => void;
  readonly key: (e: KeyboardEvent, at: number) => void;
}

/** Reordering by drag and by the arrow keys on a row's handle, which keeps the focus as its row moves. */
function useDrag(total: number, move: (from: number, to: number) => void, announce: (at: number) => void, panel: RefObject<HTMLElement | null>): Drag {
  const [from, setFrom] = useState<number | null>(null);
  const [dropAt, setDropAt] = useState<number | null>(null);
  const [focus, setFocus] = useState<number | null>(null);
  useEffect(() => {
    if (focus === null) return;
    panel.current?.querySelector<HTMLElement>(`[data-testid="pl-grip-${focus + 1}"]`)?.focus();
    setFocus(null);
  }, [focus, panel]);
  const end = () => {
    setFrom(null);
    setDropAt(null);
  };
  return {
    dropAt: from === null ? null : dropAt,
    start: (e, at) => {
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", String(at));
      setFrom(at);
    },
    over: (e, at) => {
      if (from === null) return;
      e.preventDefault();
      const box = e.currentTarget.getBoundingClientRect();
      setDropAt(e.clientY < box.top + box.height / 2 ? at : at + 1);
    },
    drop: (e) => {
      e.preventDefault();
      if (from !== null && dropAt !== null) {
        const to = dropAt > from ? dropAt - 1 : dropAt;
        move(from, to);
        announce(to);
      }
      end();
    },
    end,
    key: (e, at) => {
      const to = e.key === "ArrowUp" ? at - 1 : e.key === "ArrowDown" ? at + 1 : null;
      if (to === null) return;
      e.preventDefault();
      e.stopPropagation();
      if (to < 0 || to >= total) return;
      move(at, to);
      announce(to);
      setFocus(to);
    },
  };
}

function Panel({ list, p }: { list: Playlist; p: Props }) {
  const { t, plural } = useT();
  const { playlists } = p.view;
  const views = entryViews(list, p.items);
  const next = continueAt(list, p.items);
  const last = views.find((v) => v.entry.projectId === list.last);
  const [renaming, setRenaming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [said, setSaid] = useState("");
  const panel = useRef<HTMLDivElement>(null);
  const drag = useDrag(
    views.length,
    (from, to) => playlists.move(list.id, from, to),
    (at) => setSaid(t("playlist.moved", { n: at + 1, total: views.length })),
    panel,
  );
  const resumed = next !== null && next.id === list.last && resumeAt(next.positionS, next.durationS) > 0;
  return (
    <div className="pl-panel" data-testid="playlist-panel" data-list={list.id} ref={panel}>
      <div className="pl-head">
        {renaming ? (
          <NameForm
            initial={list.name}
            others={otherNames(playlists.lists, list.id)}
            submit={t("playlist.save")}
            testid="playlist-rename-name"
            onSubmit={async (name) => {
              await playlists.rename(list.id, name);
              setRenaming(false);
            }}
            onCancel={() => setRenaming(false)}
          />
        ) : (
          <h4 title={list.name}>{list.name}</h4>
        )}
        <span className="pl-count">{plural("playlist.count", views.length)}</span>
        <span className="spacer" />
        <button
          type="button"
          className="primary"
          data-testid="playlist-continue"
          disabled={next === null}
          title={next === null ? undefined : resumed ? t("playlist.continueTitle", { title: next.title, time: playClock(next.positionS) }) : t("playlist.playTitle", { title: next.title })}
          onClick={() => next && p.view.onPlay(list.id, next)}
        >
          <Play className="icon" aria-hidden />
          {list.last !== null && next !== null ? t("playlist.continue") : t("playlist.play")}
        </button>
        <button type="button" className="ghost icon-button" data-testid="playlist-rename" title={t("playlist.rename")} aria-label={t("playlist.rename")} onClick={() => setRenaming(true)}>
          <Pencil className="icon" aria-hidden />
        </button>
        <button type="button" className="ghost icon-button" data-testid="playlist-delete" title={t("playlist.delete")} aria-label={t("playlist.delete")} onClick={() => setDeleting(true)}>
          <Trash2 className="icon" aria-hidden />
        </button>
        <button type="button" className="ghost icon-button" data-testid="playlist-close" title={t("playlist.showAll")} aria-label={t("playlist.showAll")} onClick={() => p.view.onOpen(null)}>
          <X className="icon" aria-hidden />
        </button>
      </div>
      {last && (
        <p className="pl-last" data-testid="playlist-last">
          {t("playlist.last", { title: entryTitle(last) })}
          {last.item && last.item.positionS > 5 && <span className="num"> · {playClock(last.item.positionS)}</span>}
        </p>
      )}
      {views.length === 0 ? (
        <p className="pl-empty" data-testid="playlist-empty">
          {t("playlist.empty")}
        </p>
      ) : (
        <ol className="pl-rows" data-testid="playlist-entries" data-dragging={drag.dropAt !== null}>
          {views.map((view, at) => (
            <Row key={view.entry.projectId} view={view} at={at} total={views.length} list={list} p={p} drag={drag} />
          ))}
        </ol>
      )}
      <p className="pl-live" aria-live="polite" data-testid="playlist-said">
        {said}
      </p>
      {deleting && (
        <Dialog
          title={t("playlist.delete")}
          testid="playlist-delete-dialog"
          busy={false}
          onClose={() => setDeleting(false)}
          confirm={t("libraryDelete.confirm")}
          canConfirm
          onConfirm={() => {
            setDeleting(false);
            p.view.onOpen(null);
            playlists.remove(list.id);
          }}
          icon={<Trash2 className="icon warn" aria-hidden />}
        >
          <p>{t("playlist.deleteAsk", { name: list.name })}</p>
        </Dialog>
      )}
    </div>
  );
}

/** The playlists at the top of the library: one button each, which shows that list's videos in place of all of them. */
export function Shelf(p: Props) {
  const { t, plural } = useT();
  const { playlists, open } = p.view;
  const [creating, setCreating] = useState(false);
  const shown = playlists.lists.find((l) => l.id === open) ?? null;
  return (
    <section aria-label={t("playlist.heading")} data-testid="playlists">
      <h3>
        <ListVideo className="icon" aria-hidden />
        {t("playlist.heading")}
        <button type="button" className="ghost" data-testid="playlist-new" onClick={() => setCreating(true)}>
          <Plus className="icon" aria-hidden />
          {t("playlist.new")}
        </button>
      </h3>
      {creating && (
        <NameForm
          others={otherNames(playlists.lists, null)}
          submit={t("playlist.create")}
          testid="playlist-new-name"
          onSubmit={async (name) => {
            const made = await playlists.create(name);
            setCreating(false);
            p.view.onOpen(made.id);
          }}
          onCancel={() => setCreating(false)}
        />
      )}
      {playlists.lists.length > 0 && (
        <ul className="pl-shelf" data-testid="playlist-list">
          {playlists.lists.map((list) => (
            <li key={list.id}>
              <button
                type="button"
                className="pl-tile"
                data-testid={`playlist-${list.id}`}
                aria-pressed={list.id === open}
                title={t("playlist.show", { name: list.name })}
                onClick={() => p.view.onOpen(list.id === open ? null : list.id)}
              >
                <span className="pl-tile-name">{list.name}</span>
                <span className="pl-count">{plural("playlist.count", list.entries.length)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {shown && <Panel key={shown.id} list={shown} p={p} />}
    </section>
  );
}
