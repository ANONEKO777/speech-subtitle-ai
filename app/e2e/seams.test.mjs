import { join, resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { openSeams, profileSeam, proveNativeStubs, stubNativeWindows } from "./seams.mjs";

describe("open seams", () => {
  it("point both logs into the shots folder by default", () => {
    const seams = openSeams("shots", {});
    expect(seams.VST_OPEN_URL_LOG).toBe(join("shots", "open-url.log"));
    expect(seams.VST_OPEN_FOLDER_LOG).toBe(join("shots", "open-folder.log"));
  });

  it("keep a log the caller already chose", () => {
    expect(openSeams("shots", { VST_OPEN_URL_LOG: "x.log", VST_OPEN_FOLDER_LOG: "y.log" })).toEqual({
      VST_OPEN_URL_LOG: "x.log",
      VST_OPEN_FOLDER_LOG: "y.log",
    });
  });
});

describe("native window stub", () => {
  afterEach(() => vi.unstubAllGlobals());

  /** A page whose commands go out through `fetch`, as the shell's do. `reached` is what got to the shell. */
  function page({ stubbed = true, exportsToFolder = false, shell = () => Promise.resolve(new Response("1")) } = {}) {
    const reached = [];
    const shown = [];
    const window = {
      fetch: (url) => {
        reached.push(String(url));
        return shell(url);
      },
      Notification: class {
        constructor(title) {
          shown.push(title);
        }
      },
    };
    window.__TAURI_INTERNALS__ = {
      invoke: async (command) => {
        const response = await window.fetch(`http://ipc.localhost/${encodeURIComponent(command)}`);
        if (command.startsWith("plugin:dialog|") && reached.some((url) => url.includes("dialog"))) throw new Error("unknown command");
        return response.json();
      },
    };
    vi.stubGlobal("window", window);
    if (stubbed) stubNativeWindows({ exportsToFolder });
    return { window, reached, shown };
  }
  const send = (window, command) => window.fetch(`http://ipc.localhost/${encodeURIComponent(command)}`);

  it("answers each command that opens a window, and lets none reach the shell", async () => {
    const { window, reached } = page();
    const commands = ["pick_video", "pick_videos", "pick_text_file", "pick_folder", "save_export", "update_install", "plugin:dialog|open", "plugin:notification|notify"];
    const answers = await Promise.all(commands.map(async (command) => (await send(window, command)).json()));
    expect(answers).toEqual([null, [], null, null, null, null, null, null]);
    expect(reached).toEqual([]);
  });

  it("passes other commands and other requests on", async () => {
    const { window, reached } = page({ exportsToFolder: true });
    await send(window, "save_export");
    await send(window, "open_url");
    await window.fetch("http://127.0.0.1:5000/api/projects");
    expect(reached).toEqual(["http://ipc.localhost/save_export", "http://ipc.localhost/open_url", "http://127.0.0.1:5000/api/projects"]);
  });

  it("records a notification and shows none, also after the plugin sets the permission", () => {
    const { window, shown } = page();
    window.Notification.permission = "denied";
    new window.Notification("done", { body: "3 videos" });
    expect(window.Notification.permission).toBe("granted");
    expect(window.__vstNative.notifications).toEqual([{ title: "done", body: "3 videos" }]);
    expect(shown).toEqual([]);
  });

  it("answers a failed command as an error, so Tauri keeps sending through fetch", async () => {
    const { window } = page({ shell: () => Promise.reject(new Error("gone")) });
    const response = await send(window, "backend_info");
    expect(response.headers.get("Tauri-Response")).toBe("error");
  });

  it("is proved only when a command goes through it", async () => {
    page();
    expect(await proveNativeStubs()).toBeNull();
    page({ stubbed: false });
    expect(await proveNativeStubs()).toBe("the page has no stub");
    const bypassed = page();
    bypassed.window.__TAURI_INTERNALS__.invoke = () => Promise.resolve(null);
    expect(await proveNativeStubs()).toBe("a command did not go through the stub");
    const replaced = page();
    replaced.window.Notification = class {};
    expect(await proveNativeStubs()).toBe("window.Notification is not the stub");
  });
});

describe("profile seam", () => {
  it("gives a run on its own data folder a webview profile beside that folder", () => {
    const env = profileSeam({ VST_USER_DATA: "work/data/" });
    expect(env).toEqual({ WEBVIEW2_USER_DATA_FOLDER: `${resolve("work/data")}.webview2` });
  });

  it("keeps a profile the caller chose, and sets none for a run on the default data folder", () => {
    expect(profileSeam({ VST_USER_DATA: "work/data", WEBVIEW2_USER_DATA_FOLDER: "mine" })).toEqual({});
    expect(profileSeam({})).toEqual({});
  });
});
