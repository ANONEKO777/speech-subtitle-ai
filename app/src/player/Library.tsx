import { AudioLines, Clock, Film, ListPlus, ListVideo, ListX, Play, RotateCw, Trash2, TriangleAlert } from "lucide-react";
import { useT } from "../i18n/I18nProvider";
import type { Backend } from "../api/client";
import type { LibraryItem, UnfinishedItem, UnreadableItem } from "../api/library";
import { DEFAULT_SOURCE, sourceTag } from "../api/sourceLang";
import { type LibraryPlaylists, Shelf } from "../playlists/Shelf";
import { stepLabel } from "../progress/job";
import type { Running } from "../rerun/useRerun";
import { type Queue } from "./queue";
import { Thumb } from "./Thumb";
import { playClock } from "./transport";

/** What the cards need to offer running recognition again. */
export interface LibraryRerun {
  readonly running: Running | null;
  /** Why it cannot be started on `item` now, or null. */
  readonly blocked: (item: LibraryItem) => string | null;
  readonly onRerun: (item: LibraryItem) => void;
}

interface Props {
  readonly rerun?: LibraryRerun;
  readonly backend: Backend;
  readonly items: readonly LibraryItem[];
  readonly unfinished: readonly UnfinishedItem[];
  readonly unreadable?: readonly UnreadableItem[];
  /** Asks about deleting a video from the library. */
  readonly onDelete?: (item: { readonly id: string; readonly title: string }) => void;
  /** Goes on with a video that has no translation yet. */
  readonly onResume: (item: UnfinishedItem) => void;
  readonly queue: Queue;
  /** The project on screen, if any. */
  readonly currentId: string | null;
  /** Names of language codes, for the chips. */
  readonly names: ReadonlyMap<string, string>;
  readonly onPlay: (item: LibraryItem) => void;
  readonly onEnqueue: (id: string) => void;
  readonly onDequeue: (id: string) => void;
  readonly onQueueAll: () => void;
  /** The playlists, shown above the videos. Without them the library has none. */
  readonly playlists?: LibraryPlaylists;
}

function DeleteButton({ item, p, testid }: { item: { readonly id: string; readonly title: string }; p: Props; testid: string }) {
  const { t } = useT();
  const { onDelete } = p;
  if (!onDelete) return null;
  return (
    <button
      type="button"
      className="ghost icon-button lib-delete"
      data-testid={testid}
      title={t("libraryDelete.action")}
      aria-label={t("libraryDelete.action")}
      onClick={() => onDelete({ id: item.id, title: item.title })}
    >
      <Trash2 className="icon" aria-hidden />
    </button>
  );
}

function Card({ item, p, queued, kind }: { item: LibraryItem; p: Props; queued: boolean; kind: "recent" | "lib" }) {
  const { t } = useT();
  const resume = item.positionS > 5 && item.positionS < item.durationS - 10;
  const running = p.rerun?.running?.projectId === item.id ? p.rerun.running : null;
  const blocked = p.rerun?.blocked(item) ?? null;
  return (
    <li className="lib-card" data-testid={`${kind}-${item.id}`} data-current={item.id === p.currentId} data-missing={!item.exists}>
      <button type="button" className="lib-open" data-testid={`${kind}-play-${item.id}`} disabled={!item.exists} onClick={() => p.onPlay(item)}>
        <Thumb backend={p.backend} id={item.id} />
        <span className="lib-meta">
          <span className="lib-title" title={item.title}>
            {item.title}
          </span>
          <span className="lib-sub">
            <span className="num">{item.durationS > 0 ? playClock(item.durationS) : "—"}</span>
            {item.sourceLang !== DEFAULT_SOURCE && (
              <span className="chip chip-src" data-testid={`${kind}-src-${item.id}`} title={t("player.lib.sourceLang")}>
                {sourceTag(item.sourceLang, t)}
              </span>
            )}
            {item.langs.map((l) => (
              <span key={l} className="chip">
                {p.names.get(l) ?? l}
              </span>
            ))}
            {running ? (
              <span className="chip chip-older" data-testid={`${kind}-rerunning-${item.id}`}>
                {t("rerun.chipRunning", { percent: running.view.kind === "running" ? Math.round(running.view.overall * 100) : 0 })}
              </span>
            ) : (
              item.olderRecognition && (
                <span className="chip chip-older" data-testid={`${kind}-older-${item.id}`} title={t("rerun.chipTitle")}>
                  {t("rerun.chip")}
                </span>
              )
            )}
            {!item.exists && (
              <span className="lib-missing">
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
        <Play className="icon lib-play" aria-hidden />
      </button>
      <button
        type="button"
        className="ghost icon-button"
        data-testid={`${kind}-queue-${item.id}`}
        title={queued ? t("player.lib.queueRemove") : t("player.lib.queueAdd")}
        aria-label={queued ? t("player.lib.queueRemove") : t("player.lib.queueAdd")}
        aria-pressed={queued}
        onClick={() => (queued ? p.onDequeue(item.id) : p.onEnqueue(item.id))}
      >
        {queued ? <ListX className="icon" aria-hidden /> : <ListPlus className="icon" aria-hidden />}
      </button>
      {p.playlists && (
        <button
          type="button"
          className="ghost icon-button lib-playlist"
          data-testid={`${kind}-playlist-${item.id}`}
          title={t("playlist.addTo")}
          aria-label={t("playlist.addTo")}
          onClick={() => p.playlists?.onAddTo(item)}
        >
          <ListVideo className="icon" aria-hidden />
        </button>
      )}
      {p.rerun && (
        <button
          type="button"
          className="ghost icon-button lib-rerun"
          data-testid={`${kind}-rerecognize-${item.id}`}
          title={blocked ?? t("rerun.action")}
          aria-label={t("rerun.action")}
          disabled={blocked !== null}
          onClick={() => p.rerun?.onRerun(item)}
        >
          <AudioLines className="icon" aria-hidden />
        </button>
      )}
      <DeleteButton item={item} p={p} testid={`${kind}-delete-${item.id}`} />
    </li>
  );
}

function UnfinishedCard({ item, p }: { item: UnfinishedItem; p: Props }) {
  const { t } = useT();
  const target = p.names.get(item.target) ?? item.target;
  return (
    <li className="lib-card" data-testid={`unfinished-${item.id}`} data-current={false} data-missing={!item.exists}>
      <button type="button" className="lib-open" data-testid={`unfinished-resume-${item.id}`} disabled={!item.exists} title={item.videoPath} onClick={() => p.onResume(item)}>
        <Thumb backend={p.backend} id={item.id} />
        <span className="lib-meta">
          <span className="lib-title">{item.title}</span>
          <span className="lib-sub">
            {item.sourceLang !== DEFAULT_SOURCE && (
              <span className="chip chip-src" title={t("player.lib.sourceLang")}>
                {sourceTag(item.sourceLang, t)}
              </span>
            )}
            <span className="chip">{target}</span>
            {item.exists ? (
              <span data-testid={`unfinished-step-${item.id}`}>{t("player.lib.stoppedStep", { step: stepLabel(item.step, target, t) })}</span>
            ) : (
              <span className="lib-missing">
                <TriangleAlert className="icon" aria-hidden />
                {t("player.lib.missing")}
              </span>
            )}
          </span>
          {item.exists && (
            <span className="lib-resume">
              <RotateCw className="icon" aria-hidden />
              {t("player.lib.resume")}
            </span>
          )}
        </span>
      </button>
      <DeleteButton item={item} p={p} testid={`unfinished-delete-${item.id}`} />
    </li>
  );
}

function UnreadableCard({ item, p }: { item: UnreadableItem; p: Props }) {
  const { t } = useT();
  return (
    <li className="lib-card" data-testid={`unreadable-${item.id}`}>
      <div className="lib-plain" title={item.videoPath ?? undefined}>
        <div className="thumb">
          <Film className="icon" aria-hidden />
        </div>
        <span className="lib-meta">
          <span className="lib-title">{item.title}</span>
          <span className="lib-sub">
            <span className="lib-missing">
              <TriangleAlert className="icon" aria-hidden />
              {t("libraryDelete.unreadableChip")}
            </span>
          </span>
        </span>
      </div>
      <DeleteButton item={item} p={p} testid={`unreadable-delete-${item.id}`} />
    </li>
  );
}

export function Library(p: Props) {
  const { t } = useT();
  const recent = [...p.items].filter((i) => i.openedAtMs > 0).slice(0, 4);
  const byId = new Map(p.items.map((i) => [i.id, i]));
  const queued = new Set(p.queue.ids);
  const unreadable = p.unreadable ?? [];
  if (p.items.length === 0 && p.unfinished.length === 0 && unreadable.length === 0) {
    return (
      <p className="side-empty" data-testid="library-empty">
        {t("player.lib.empty")}
      </p>
    );
  }
  const lists = p.playlists;
  const filtered = lists?.playlists.lists.some((l) => l.id === lists.open) === true;
  return (
    <div className="library" data-testid="library">
      {lists && <Shelf backend={p.backend} view={lists} items={p.items} currentId={p.currentId} />}
      {!filtered && <Everything p={p} recent={recent} byId={byId} queued={queued} unreadable={unreadable} />}
    </div>
  );
}

/** Every video of the library, which an open playlist replaces with its own. */
function Everything({ p, recent, byId, queued, unreadable }: {
  p: Props;
  recent: readonly LibraryItem[];
  byId: ReadonlyMap<string, LibraryItem>;
  queued: ReadonlySet<string>;
  unreadable: readonly UnreadableItem[];
}) {
  const { t } = useT();
  return (
    <>
      {p.unfinished.length > 0 && (
        <section aria-label={t("player.lib.unfinished")}>
          <h3>{t("player.lib.unfinished")}</h3>
          <ul className="lib-grid" data-testid="unfinished-list">
            {p.unfinished.map((item) => (
              <UnfinishedCard key={item.id} item={item} p={p} />
            ))}
          </ul>
        </section>
      )}
      {p.queue.ids.length > 0 && (
        <section aria-label={t("player.lib.queue")}>
          <h3>{t("player.lib.queue")}</h3>
          <ol className="queue" data-testid="queue-list">
            {p.queue.ids.map((id, i) => {
              const item = byId.get(id);
              return (
                <li key={id} data-testid={`queue-item-${i + 1}`} data-current={id === p.queue.current}>
                  <button type="button" className="queue-open" disabled={!item?.exists} onClick={() => item && p.onPlay(item)}>
                    <span className="num">{i + 1}</span>
                    <span className="lib-title">{item?.title ?? id}</span>
                  </button>
                  <button type="button" className="ghost icon-button" aria-label={t("player.lib.queueRemove")} onClick={() => p.onDequeue(id)}>
                    <ListX className="icon" aria-hidden />
                  </button>
                </li>
              );
            })}
          </ol>
        </section>
      )}
      {recent.length > 0 && (
        <section aria-label={t("player.lib.recent")}>
          <h3>
            <Clock className="icon" aria-hidden />
            {t("player.lib.recent")}
          </h3>
          <ul className="lib-grid" data-testid="recent-list">
            {recent.map((item) => (
              <Card key={item.id} item={item} p={p} queued={queued.has(item.id)} kind="recent" />
            ))}
          </ul>
        </section>
      )}
      {p.items.length > 0 && (
        <section aria-label={t("player.lib.all")}>
          <h3>
            {t("player.lib.all")}
            <button type="button" className="ghost" data-testid="queue-all" onClick={p.onQueueAll}>
              <ListPlus className="icon" aria-hidden />
              {t("player.lib.queueAll")}
            </button>
          </h3>
          <ul className="lib-grid" data-testid="library-list">
            {p.items.map((item) => (
              <Card key={item.id} item={item} p={p} queued={queued.has(item.id)} kind="lib" />
            ))}
          </ul>
        </section>
      )}
      {unreadable.length > 0 && (
        <section aria-label={t("libraryDelete.unreadableHeading")}>
          <h3>{t("libraryDelete.unreadableHeading")}</h3>
          <ul className="lib-grid" data-testid="unreadable-list">
            {unreadable.map((item) => (
              <UnreadableCard key={item.id} item={item} p={p} />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
