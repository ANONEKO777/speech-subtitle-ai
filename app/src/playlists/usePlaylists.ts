import { useCallback, useEffect, useRef, useState } from "react";
import type { Backend } from "../api/client";
import { type Said, said } from "../i18n/notice";
import {
  type Playlist,
  addToPlaylist,
  createPlaylist,
  deletePlaylist,
  fetchPlaylists,
  openedFromPlaylist,
  orderPlaylist,
  removeFromPlaylist,
  renamePlaylist,
} from "./api";
import { moved } from "./model";

export interface Playlists {
  readonly lists: readonly Playlist[];
  /** Rejects with why the list was not made. */
  readonly create: (name: string) => Promise<Playlist>;
  readonly rename: (id: string, name: string) => Promise<void>;
  readonly remove: (id: string) => void;
  readonly add: (id: string, projectId: string) => void;
  readonly drop: (id: string, projectId: string) => void;
  readonly move: (id: string, from: number, to: number) => void;
  readonly opened: (id: string, projectId: string) => void;
}

/**
 * The playlists, read again whenever `seen` changes: the library's own reads, which follow the queue finishing a
 * video into a list and a deletion taking one out. A change shows at once from the backend's answer; a refused one
 * is said through `onError` and the lists are read again. Reads and changes go one at a time, so a late answer never
 * undoes a later one, as two quick moves of one video could.
 */
export function usePlaylists(backend: Backend | null, seen: unknown, onError: (reason: Said) => void): Playlists {
  const [lists, setLists] = useState<readonly Playlist[]>([]);
  const turn = useRef<Promise<unknown>>(Promise.resolve());
  const inTurn = useCallback((step: () => Promise<unknown>) => {
    turn.current = turn.current.then(step, step);
  }, []);
  const reread = useCallback(() => {
    if (backend) inTurn(() => fetchPlaylists(backend).then(setLists, () => undefined));
  }, [backend, inTurn]);
  useEffect(reread, [reread, seen]);

  const put = useCallback((list: Playlist) => setLists((all) => (all.some((l) => l.id === list.id) ? all.map((l) => (l.id === list.id ? list : l)) : [...all, list])), []);
  const failed = useCallback(
    (e: unknown) => {
      onError(said(e));
      reread();
    },
    [onError, reread],
  );
  const change = useCallback(
    (request: (b: Backend) => Promise<Playlist>) => {
      if (backend) inTurn(() => request(backend).then(put, failed));
    },
    [backend, inTurn, put, failed],
  );

  const create = useCallback(
    async (name: string): Promise<Playlist> => {
      if (!backend) throw new Error("the backend is not ready");
      const made = await createPlaylist(backend, name);
      put(made);
      return made;
    },
    [backend, put],
  );
  const rename = useCallback(
    async (id: string, name: string): Promise<void> => {
      if (!backend) throw new Error("the backend is not ready");
      put(await renamePlaylist(backend, id, name));
    },
    [backend, put],
  );
  const remove = useCallback(
    (id: string) => {
      if (!backend) return;
      setLists((all) => all.filter((l) => l.id !== id));
      deletePlaylist(backend, id).catch(failed);
    },
    [backend, failed],
  );
  const move = useCallback(
    (id: string, from: number, to: number) => {
      const list = lists.find((l) => l.id === id);
      if (!list || from === to) return;
      const entries = moved(list.entries, from, to);
      put({ ...list, entries });
      change((b) => orderPlaylist(b, id, entries.map((e) => e.projectId)));
    },
    [lists, put, change],
  );
  return {
    lists,
    create,
    rename,
    remove,
    move,
    add: useCallback((id: string, projectId: string) => change((b) => addToPlaylist(b, id, projectId)), [change]),
    drop: useCallback(
      (id: string, projectId: string) => {
        setLists((all) => all.map((l) => (l.id === id ? { ...l, entries: l.entries.filter((e) => e.projectId !== projectId) } : l)));
        change((b) => removeFromPlaylist(b, id, projectId));
      },
      [change],
    ),
    opened: useCallback((id: string, projectId: string) => change((b) => openedFromPlaylist(b, id, projectId)), [change]),
  };
}
