import { type Backend, ApiError, asRecord, call } from "../api/client";

export interface PlaylistEntry {
  readonly projectId: string;
  /** The video as it was when it joined, to name an entry whose project is gone. */
  readonly videoPath: string;
}

export interface Playlist {
  readonly id: string;
  readonly name: string;
  readonly entries: readonly PlaylistEntry[];
  /** The project last opened from this list, or null. */
  readonly last: string | null;
}

export function parsePlaylist(value: unknown): Playlist {
  const o = asRecord(value);
  if (typeof o?.["id"] !== "string" || typeof o["name"] !== "string" || !Array.isArray(o["entries"])) {
    throw new ApiError(500, "unexpected playlist reply");
  }
  const entries = o["entries"].flatMap((raw): PlaylistEntry[] => {
    const e = asRecord(raw);
    return typeof e?.["project_id"] === "string" && typeof e["video_path"] === "string" ? [{ projectId: e["project_id"], videoPath: e["video_path"] }] : [];
  });
  return { id: o["id"], name: o["name"], entries, last: typeof o["last"] === "string" ? o["last"] : null };
}

export async function fetchPlaylists(b: Backend): Promise<Playlist[]> {
  const lists = asRecord(await call(b, "/api/playlists"))?.["playlists"];
  if (!Array.isArray(lists)) throw new ApiError(500, "unexpected playlists reply");
  return lists.map(parsePlaylist);
}

const at = (id: string, rest = "") => `/api/playlists/${encodeURIComponent(id)}${rest}`;
const send = async (b: Backend, path: string, method: string, body?: unknown) =>
  parsePlaylist(await call(b, path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) }));

export const createPlaylist = (b: Backend, name: string) => send(b, "/api/playlists", "POST", { name });
export const renamePlaylist = (b: Backend, id: string, name: string) => send(b, at(id), "PATCH", { name });
export const deletePlaylist = async (b: Backend, id: string): Promise<void> => {
  await call(b, at(id), { method: "DELETE" });
};
export const addToPlaylist = (b: Backend, id: string, projectId: string) => send(b, at(id, "/entries"), "POST", { project_id: projectId });
export const removeFromPlaylist = (b: Backend, id: string, projectId: string) => send(b, at(id, `/entries/${encodeURIComponent(projectId)}`), "DELETE");
export const orderPlaylist = (b: Backend, id: string, projectIds: readonly string[]) => send(b, at(id, "/order"), "PUT", { project_ids: projectIds });
export const openedFromPlaylist = (b: Backend, id: string, projectId: string) => send(b, at(id, "/last"), "PUT", { project_id: projectId });
