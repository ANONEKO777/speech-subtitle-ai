import { afterEach, describe, expect, it, vi } from "vitest";
import { type BackendStatus, watchBackend } from "./backend";

const tauri = vi.hoisted(() => ({
  invoke: vi.fn<(command: string, args?: unknown) => Promise<unknown>>(),
  listeners: new Map<string, (event: { payload: unknown }) => void>(),
}));
vi.mock("@tauri-apps/api/core", () => ({ invoke: tauri.invoke }));
vi.mock("@tauri-apps/api/event", () => ({
  listen: (name: string, handler: (event: { payload: unknown }) => void) => {
    tauri.listeners.set(name, handler);
    return Promise.resolve(() => undefined);
  },
}));
vi.mock("@tauri-apps/api/webview", () => ({ getCurrentWebview: () => ({}) }));

afterEach(() => {
  tauri.invoke.mockReset();
  tauri.listeners.clear();
});

const failure = { message: "The backend stopped before it was ready.", notices: [] };
const failed: BackendStatus = { kind: "failed", error: { text: failure.message, notices: [] } };
const backend = { port: 7, token: "t" };

/** The shell's state at the moment the window asks. */
function shellHolds(held: { backend?: unknown; failure?: unknown }) {
  tauri.invoke.mockImplementation((command) =>
    Promise.resolve(command === "backend_info" ? (held.backend ?? null) : command === "backend_failure" ? (held.failure ?? null) : null),
  );
}

describe("watching the backend", () => {
  it("learns that the backend failed before the window listened, by asking for it", async () => {
    shellHolds({ failure });
    const seen: BackendStatus[] = [];

    await watchBackend((status) => seen.push(status));

    expect(seen).toEqual([failed]);
  });

  it("learns that the backend failed after the window listened, from the event", async () => {
    shellHolds({});
    const seen: BackendStatus[] = [];
    await watchBackend((status) => seen.push(status));
    expect(seen).toEqual([]);

    tauri.listeners.get("backend-failed")!({ payload: failure });

    expect(seen).toEqual([failed]);
  });

  it("learns that the backend is ready before the window listened, without asking for a failure", async () => {
    shellHolds({ backend });
    const seen: BackendStatus[] = [];

    await watchBackend((status) => seen.push(status));

    expect(seen).toEqual([{ kind: "ready", backend }]);
    expect(tauri.invoke).not.toHaveBeenCalledWith("backend_failure");
  });

  it("learns that the backend is ready from the event", async () => {
    shellHolds({});
    const seen: BackendStatus[] = [];
    await watchBackend((status) => seen.push(status));

    tauri.listeners.get("backend-ready")!({ payload: backend });

    expect(seen).toEqual([{ kind: "ready", backend }]);
  });
});
