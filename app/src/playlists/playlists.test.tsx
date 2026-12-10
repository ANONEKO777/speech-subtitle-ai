// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LibraryItem } from "../api/library";
import { AddDialog, rowsFor } from "../batch/AddDialog";
import { I18nProvider } from "../i18n/I18nProvider";
import { AddToList } from "./AddToList";
import { type LibraryPlaylists, Shelf } from "./Shelf";
import { usePlaylists } from "./usePlaylists";

const backend = { port: 1, token: "t" };

interface Stored {
  id: string;
  name: string;
  entries: { project_id: string; video_path: string }[];
  last: string | null;
}

/** The playlist routes over a list in memory, and a queue that takes anything. */
function fakeBackend(lists: Stored[], queued: unknown = { added: [{}, {}], skipped: [] }) {
  let made = 0;
  const reply = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status }));
  const fetchImpl = vi.fn((url: string, init: RequestInit = {}) => {
    const path = new URL(url).pathname;
    const body = init.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
    const method = init.method ?? "GET";
    if (path === "/api/queue/items") return reply(queued, 201);
    if (path === "/api/playlists" && method === "GET") return reply({ playlists: lists });
    if (path === "/api/playlists" && method === "POST") {
      const list = { id: `new${++made}`, name: String(body["name"]), entries: [], last: null };
      lists.push(list);
      return reply(list, 201);
    }
    const [, , , id, part, pid] = path.split("/");
    const list = lists.find((l) => l.id === id);
    if (!list) return reply({ detail: "There is no playlist" }, 404);
    if (method === "DELETE" && part === undefined) {
      lists.splice(lists.indexOf(list), 1);
      return reply({ ok: true });
    }
    if (part === "entries" && method === "POST") list.entries.push({ project_id: String(body["project_id"]), video_path: "D:/v/x.mp4" });
    if (part === "entries" && method === "DELETE") list.entries = list.entries.filter((e) => e.project_id !== pid);
    if (part === "order") {
      const order = body["project_ids"] as string[];
      list.entries = order.flatMap((p) => list.entries.filter((e) => e.project_id === p));
    }
    if (part === "last") list.last = String(body["project_id"]);
    return reply(list);
  });
  vi.stubGlobal("fetch", fetchImpl);
  const sent = (method: string, end: string) =>
    fetchImpl.mock.calls.filter(([url, init]) => (init?.method ?? "GET") === method && new URL(url).pathname.endsWith(end)).map(([, init]) => (init?.body ? JSON.parse(String(init.body)) : null));
  return { fetchImpl, sent };
}

const item = (id: string, over: Partial<LibraryItem> = {}): LibraryItem => ({
  id,
  videoPath: `D:/v/${id}.mp4`,
  title: `talk ${id}`,
  exists: true,
  langs: ["zh-TW"],
  sourceLang: "en",
  olderRecognition: false,
  rerunJob: null,
  durationS: 600,
  positionS: 0,
  openedAtMs: 0,
  ...over,
});

const entries = (...ids: string[]) => ids.map((id) => ({ project_id: id, video_path: `D:/v/${id}.mp4` }));

function Harness({ items, onPlay }: { items: LibraryItem[]; onPlay: LibraryPlaylists["onPlay"] }) {
  const playlists = usePlaylists(backend, items, () => undefined);
  const [open, setOpen] = [playlists.lists[0]?.id ?? null, () => undefined];
  return <Shelf backend={backend} items={items} currentId={null} view={{ playlists, open, onOpen: setOpen, onPlay, onAddTo: () => undefined }} />;
}

beforeEach(() => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const wrap = (ui: React.ReactNode) => <I18nProvider initial="en">{ui}</I18nProvider>;

describe("an open playlist", () => {
  it("moves a video with the arrow keys on its handle, keeps the focus on it, says where it went and sends the order", async () => {
    const { sent } = fakeBackend([{ id: "k", name: "Kirby", entries: entries("a", "b", "c"), last: null }]);
    render(wrap(<Harness items={[item("a"), item("b"), item("c")]} onPlay={() => undefined} />));
    const grip = await screen.findByTestId("pl-grip-1");
    grip.focus();
    fireEvent.keyDown(grip, { key: "ArrowDown" });
    await waitFor(() => expect(sent("PUT", "/order")).toEqual([{ project_ids: ["b", "a", "c"] }]));
    expect(screen.getByTestId("pl-entry-2").dataset["project"]).toBe("a");
    expect(document.activeElement).toBe(screen.getByTestId("pl-grip-2"));
    expect(screen.getByTestId("playlist-said").textContent).toBe("Moved to 2 of 3");
    fireEvent.keyDown(screen.getByTestId("pl-grip-1"), { key: "ArrowUp" });
    expect(sent("PUT", "/order")).toHaveLength(1);
  });

  it("continues with the video last opened, and shows a video the library lost as missing", async () => {
    fakeBackend([{ id: "k", name: "Kirby", entries: entries("a", "gone", "b"), last: "b" }]);
    const onPlay = vi.fn();
    render(wrap(<Harness items={[item("a"), item("b", { positionS: 125 })]} onPlay={onPlay} />));
    const go = await screen.findByTestId("playlist-continue");
    expect(go.textContent).toBe("Continue");
    expect(go.title).toBe("Continue “talk b” from 2:05");
    expect(screen.getByTestId("playlist-last").textContent).toBe("Last watched: talk b · 2:05");
    expect(screen.getByTestId("pl-missing-2")).toBeTruthy();
    expect((screen.getByTestId("pl-play-2") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(go);
    expect(onPlay).toHaveBeenCalledWith("k", expect.objectContaining({ id: "b" }));
  });

  it("is deleted only after the question, and its videos are not touched", async () => {
    const { sent } = fakeBackend([{ id: "k", name: "Kirby", entries: entries("a"), last: null }]);
    render(wrap(<Harness items={[item("a")]} onPlay={() => undefined} />));
    fireEvent.click(await screen.findByTestId("playlist-delete"));
    expect(screen.getByTestId("playlist-delete-dialog").textContent).toContain("Delete the playlist “Kirby”? The videos stay in the library.");
    fireEvent.click(screen.getByTestId("playlist-delete-dialog-confirm"));
    await waitFor(() => expect(sent("DELETE", "/api/playlists/k")).toHaveLength(1));
    expect(screen.queryByTestId("playlist-panel")).toBeNull();
    expect(sent("DELETE", "/entries/a")).toHaveLength(0);
  });

  it("refuses a name another list has before it sends anything", async () => {
    const { sent } = fakeBackend([{ id: "k", name: "Kirby", entries: [], last: null }]);
    render(wrap(<Harness items={[item("a")]} onPlay={() => undefined} />));
    fireEvent.click(await screen.findByTestId("playlist-new"));
    fireEvent.change(screen.getByTestId("playlist-new-name"), { target: { value: " kirby " } });
    expect(screen.getByTestId("playlist-new-name-error").textContent).toBe("A playlist with this name already exists.");
    expect((screen.getByTestId("playlist-new-name-submit") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByTestId("playlist-new-name"), { target: { value: "Game dev" } });
    fireEvent.click(screen.getByTestId("playlist-new-name-submit"));
    await waitFor(() => expect(sent("POST", "/api/playlists")).toEqual([{ name: "Game dev" }]));
    await screen.findByText("Game dev");
  });
});

describe("filling lists", () => {
  it("a video's dialog puts it in a list, takes it out, and makes a new list with it", async () => {
    const { sent } = fakeBackend([{ id: "k", name: "Kirby", entries: [], last: null }]);
    function Dialog() {
      const playlists = usePlaylists(backend, null, () => undefined);
      return <AddToList item={item("a")} playlists={playlists} onClose={() => undefined} />;
    }
    render(wrap(<Dialog />));
    const box = (await screen.findByTestId("add-to-playlist-k")) as HTMLInputElement;
    fireEvent.click(box);
    await waitFor(() => expect(box.checked).toBe(true));
    fireEvent.click(box);
    await waitFor(() => expect(box.checked).toBe(false));
    fireEvent.change(screen.getByTestId("add-to-playlist-new"), { target: { value: "Talks" } });
    fireEvent.click(screen.getByTestId("add-to-playlist-new-submit"));
    await waitFor(() => expect(sent("POST", "/new1/entries")).toEqual([{ project_id: "a" }]));
    expect(sent("POST", "/k/entries")).toEqual([{ project_id: "a" }]);
    expect(sent("DELETE", "/k/entries/a")).toHaveLength(1);
    expect((screen.getByTestId("add-to-playlist-new") as HTMLInputElement).value).toBe("");
  });

  it("the batch dialog makes the new list first and queues the videos into it", async () => {
    const { sent } = fakeBackend([{ id: "k", name: "Kirby", entries: [], last: null }]);
    const languages = { defaultCode: "zh-TW", languages: [], unavailable: {}, targets: {} };
    function Batch() {
      const playlists = usePlaylists(backend, null, () => undefined);
      return <AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.mp4", "D:/b.mp4"], ["zh-TW"], "en")} onClose={() => undefined} onAdded={() => undefined} playlists={playlists} />;
    }
    render(wrap(<Batch />));
    await screen.findByRole("option", { name: "Kirby" });
    fireEvent.change(screen.getByTestId("add-playlist"), { target: { value: "+new" } });
    fireEvent.change(screen.getByTestId("add-playlist-name"), { target: { value: "KIRBY" } });
    expect((screen.getByTestId("add-submit") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByTestId("add-playlist-name"), { target: { value: "Kirby season 2" } });
    await act(async () => {
      fireEvent.click(screen.getByTestId("add-submit"));
    });
    await waitFor(() => expect(sent("POST", "/api/queue/items")).toHaveLength(1));
    expect(sent("POST", "/api/playlists")).toEqual([{ name: "Kirby season 2" }]);
    expect(sent("POST", "/api/queue/items")[0].playlist).toBe("new1");
  });

  it("the batch dialog takes back the list it made when every file was skipped, and makes it again on a retry", async () => {
    const lists: Stored[] = [{ id: "k", name: "Kirby", entries: [], last: null }];
    const skipped = { added: [], skipped: [{ path: "D:/a.mp4", reason: { text: "not a video", notices: [] } }] };
    const { sent } = fakeBackend(lists, skipped);
    const languages = { defaultCode: "zh-TW", languages: [], unavailable: {}, targets: {} };
    function Batch() {
      const playlists = usePlaylists(backend, null, () => undefined);
      return <AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.mp4"], ["zh-TW"], "en")} onClose={() => undefined} onAdded={() => undefined} playlists={playlists} />;
    }
    render(wrap(<Batch />));
    await screen.findByRole("option", { name: "Kirby" });
    fireEvent.change(screen.getByTestId("add-playlist"), { target: { value: "+new" } });
    fireEvent.change(screen.getByTestId("add-playlist-name"), { target: { value: "Season 2" } });
    await act(async () => {
      fireEvent.click(screen.getByTestId("add-submit"));
    });
    await waitFor(() => expect(sent("DELETE", "/new1")).toHaveLength(1));
    expect(lists.map((l) => l.name)).toEqual(["Kirby"]);
    expect((screen.getByTestId("add-playlist") as HTMLSelectElement).value).toBe("+new");
    expect((screen.getByTestId("add-playlist-name") as HTMLInputElement).value).toBe("Season 2");
  });

  it("the batch dialog queues into a list that exists, and into none by default", async () => {
    const { sent } = fakeBackend([{ id: "k", name: "Kirby", entries: [], last: null }]);
    const languages = { defaultCode: "zh-TW", languages: [], unavailable: {}, targets: {} };
    function Batch() {
      const playlists = usePlaylists(backend, null, () => undefined);
      return <AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.mp4"], ["zh-TW"], "en")} onClose={() => undefined} onAdded={() => undefined} playlists={playlists} />;
    }
    render(wrap(<Batch />));
    await screen.findByRole("option", { name: "Kirby" });
    fireEvent.click(screen.getByTestId("add-submit"));
    await waitFor(() => expect(sent("POST", "/api/queue/items")).toHaveLength(1));
    expect(sent("POST", "/api/queue/items")[0]).not.toHaveProperty("playlist");
    cleanup();
    render(wrap(<Batch />));
    await screen.findByRole("option", { name: "Kirby" });
    fireEvent.change(screen.getByTestId("add-playlist"), { target: { value: "k" } });
    fireEvent.click(screen.getByTestId("add-submit"));
    await waitFor(() => expect(sent("POST", "/api/queue/items")).toHaveLength(2));
    expect(sent("POST", "/api/queue/items")[1].playlist).toBe("k");
  });
});
