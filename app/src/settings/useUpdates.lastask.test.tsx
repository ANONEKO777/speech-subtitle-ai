// @vitest-environment jsdom
// @ts-expect-error the app compiles without Node's types, and vitest runs this file in Node
import { createServer } from "node:net";
// @ts-expect-error as above
import { transferableAbortController } from "node:util";
import { invoke } from "@tauri-apps/api/core";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { UpdateBanner } from "./UpdateBanner";
import * as update from "./update";
import { type AskBackend, useUpdates } from "./useUpdates";
import { fetchBackendWork } from "./work";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("./update", async (orig) => ({
  ...(await orig<typeof import("./update")>()),
  updateBuildInfo: vi.fn(),
  updateCheck: vi.fn(),
  updateDownload: vi.fn(),
  updateInstall: vi.fn(),
}));

// fetch here is Node's and the page's AbortSignal is jsdom's. Node 24 refuses that signal before it
// connects, so no ask would reach the server below. A browser has one AbortSignal for both.
vi.stubGlobal("AbortSignal", transferableAbortController().signal.constructor);
afterAll(() => {
  vi.unstubAllGlobals();
});

const UNSURE = "無法確認後端是否還有工作在進行，所以這次沒有安裝。請再按一次，會重新確認。";

type Mode = "idle" | "reset" | "silent";
interface Socket {
  on(event: "data" | "close" | "error", listener: () => void): void;
  end(data: string): void;
  destroy(): void;
  resetAndDestroy(): void;
}

async function localBackend() {
  let mode: Mode = "idle";
  let answered = 0;
  const open = new Set<Socket>();
  const server = createServer((socket: Socket) => {
    open.add(socket);
    socket.on("close", () => open.delete(socket));
    socket.on("error", () => {});
    socket.on("data", () => {
      const body = '{"work":[]}';
      if (mode === "idle") {
        socket.end(`HTTP/1.1 200 OK\r\ncontent-type: application/json\r\ncontent-length: ${body.length}\r\nconnection: close\r\n\r\n${body}`);
        answered += 1;
      }
      if (mode === "reset") socket.resetAndDestroy();
    });
  });
  const listen = (port: number) => new Promise<void>((done) => server.listen(port, "127.0.0.1", done));
  await listen(0);
  const port: number = server.address().port;
  const stop = () =>
    new Promise<void>((done) => {
      open.forEach((s) => s.destroy());
      if (server.listening) server.close(() => done());
      else done();
    });
  return {
    port,
    stop,
    answered: () => answered,
    async answer(next: Mode | "refused") {
      if (next === "refused") return stop();
      mode = next;
      if (!server.listening) await listen(port);
    },
  };
}

let backend: Awaited<ReturnType<typeof localBackend>>;
let shellSaysEnded: () => Promise<unknown>;

beforeEach(async () => {
  localStorage.clear();
  shellSaysEnded = () => Promise.resolve(false);
  vi.mocked(invoke).mockImplementation((command) => (command === "backend_ended" ? shellSaysEnded() : Promise.reject(new Error(command))));
  vi.mocked(update.updateBuildInfo).mockResolvedValue({ supported: true, current: "0.1.0" });
  vi.mocked(update.updateCheck).mockResolvedValue({ state: "available", current: "0.1.0", version: "0.2.0", notes: null });
  vi.mocked(update.updateDownload).mockResolvedValue();
  vi.mocked(update.updateInstall).mockResolvedValue();
  backend = await localBackend();
});
afterEach(async () => {
  cleanup();
  vi.clearAllMocks();
  await backend.stop();
});

function Window({ ask }: { ask: AskBackend }) {
  return <UpdateBanner updates={useUpdates(null, 0, ask)} />;
}
const askServer: AskBackend = () => fetchBackendWork({ port: backend.port, token: "t" });
const wait = (ms: number) => act(() => new Promise<void>((done) => setTimeout(done, ms)));
const settle = async () => {
  for (let i = 0; i < 4; i++) await wait(30);
};
const click = (id: string) => fireEvent.click(screen.getByTestId(id));

type Failure = "refused" | "reset" | "silent";
const untilAskFails = (failure: Failure) => (failure === "silent" ? wait(3400) : settle());

async function renderThenInstallWhile(failure: Failure) {
  render(<Window ask={askServer} />);
  await waitFor(() => expect(backend.answered(), "asks that reached the server").toBeGreaterThan(0));
  await settle();
  await backend.answer(failure);
  click("update-banner-install");
  await untilAskFails(failure);
}

describe.each(["refused", "reset", "silent"] as const)("a last ask that is %s", (failure) => {
  it("installs nothing while the backend process runs, says why, and asks again on the next click", async () => {
    await renderThenInstallWhile(failure);
    expect(update.updateInstall).not.toHaveBeenCalled();
    expect(screen.getByTestId("update-banner-blocked").textContent).toBe(UNSURE);
    click("update-banner-install-now");
    await untilAskFails(failure);
    expect(update.updateInstall).not.toHaveBeenCalled();
    await backend.answer("idle");
    click("update-banner-install-now");
    await settle();
    expect(update.updateInstall).toHaveBeenCalledTimes(1);
  }, 15000);

  it("installs once the shell says the backend process has ended", async () => {
    shellSaysEnded = () => Promise.resolve(true);
    await renderThenInstallWhile(failure);
    expect(update.updateInstall).toHaveBeenCalledTimes(1);
  }, 10000);
});

describe("a failed last ask", () => {
  it.each([
    ["cannot say", () => Promise.reject(new Error("no such command"))],
    ["answers with something else", () => Promise.resolve("true")],
  ])("installs nothing when the shell %s", async (_, answer) => {
    shellSaysEnded = answer;
    await renderThenInstallWhile("refused");
    expect(update.updateInstall).not.toHaveBeenCalled();
    expect(screen.getByTestId("update-banner-blocked").textContent).toBe(UNSURE);
  });

  it("installs nothing for a TypeError out of a bug while the backend process runs", async () => {
    const ask = vi.fn<AskBackend>().mockResolvedValueOnce([]).mockRejectedValue(new TypeError("work.every is not a function"));
    render(<Window ask={ask} />);
    await settle();
    click("update-banner-install");
    await settle();
    expect(update.updateInstall).not.toHaveBeenCalled();
    expect(screen.getByTestId("update-banner-blocked").textContent).toBe(UNSURE);
  });
});
