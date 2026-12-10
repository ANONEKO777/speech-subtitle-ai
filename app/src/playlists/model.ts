import type { LibraryItem } from "../api/library";
import { resumeAt } from "../player/transport";
import type { Playlist, PlaylistEntry } from "./api";

/** An entry with the library video it names, or null when the library no longer has one with subtitles. */
export interface EntryView {
  readonly entry: PlaylistEntry;
  readonly item: LibraryItem | null;
}

const fileTitle = (path: string) => path.slice(Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/")) + 1).replace(/\.[^.]+$/, "");

export const entryTitle = ({ entry, item }: EntryView) => item?.title ?? (fileTitle(entry.videoPath) || entry.projectId);

export const playable = (view: EntryView): view is EntryView & { readonly item: LibraryItem } => view.item?.exists === true;

export function entryViews(list: Playlist, library: readonly LibraryItem[]): EntryView[] {
  const byId = new Map(library.map((i) => [i.id, i]));
  return list.entries.map((entry) => ({ entry, item: byId.get(entry.projectId) ?? null }));
}

/** The next (1) or previous (-1) video that can play, from `current`. Null at either end, or when the list does not hold `current`. */
export function stepInList(list: Playlist, library: readonly LibraryItem[], current: string, dir: 1 | -1): LibraryItem | null {
  const views = entryViews(list, library);
  const at = views.findIndex((v) => v.entry.projectId === current);
  if (at < 0) return null;
  for (let i = at + dir; i >= 0 && i < views.length; i += dir) {
    const view = views[i];
    if (view && playable(view)) return view.item;
  }
  return null;
}

/**
 * Where "continue" goes: the video last opened from the list, at its saved position. One watched to its end
 * gives way to the next video that can play. When that video's file is gone, so does it, so the list goes on
 * from where it stood. With no such video after it, or none opened yet, the first that can play.
 */
export function continueAt(list: Playlist, library: readonly LibraryItem[]): LibraryItem | null {
  const views = entryViews(list, library);
  const lastAt = views.findIndex((v) => v.entry.projectId === list.last);
  const last = views[lastAt];
  if (last && playable(last)) {
    const ended = last.item.positionS > 5 && resumeAt(last.item.positionS, last.item.durationS) === 0;
    return ended ? (stepInList(list, library, last.item.id, 1) ?? last.item) : last.item;
  }
  const after = lastAt < 0 ? undefined : views.slice(lastAt + 1).find(playable);
  return after?.item ?? views.find(playable)?.item ?? null;
}

/** `ids` with the one at `from` moved to `to`. */
export function moved<T>(ids: readonly T[], from: number, to: number): T[] {
  const out = [...ids];
  const [one] = out.splice(from, 1);
  if (one === undefined) return out;
  out.splice(Math.max(0, Math.min(to, out.length)), 0, one);
  return out;
}

/** Two names are one when they differ only in case or in the spaces around them, as the backend counts them. */
export const sameName = (a: string, b: string) => a.trim().toLocaleLowerCase() === b.trim().toLocaleLowerCase();
