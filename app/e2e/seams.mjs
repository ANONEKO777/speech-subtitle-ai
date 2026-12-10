// Variables that make the shell record "open this" instead of doing it. Every launch gets them, so
// no driver can start a real browser or Explorer window.
import { join, resolve } from "node:path";

/** Defaults for the two open seams, inside `shots`; a value already in `env` wins. */
export function openSeams(shots, env) {
  return {
    VST_OPEN_URL_LOG: env.VST_OPEN_URL_LOG ?? join(shots, "open-url.log"),
    VST_OPEN_FOLDER_LOG: env.VST_OPEN_FOLDER_LOG ?? join(shots, "open-folder.log"),
  };
}

/**
 * A webview profile for a run on its own data folder, beside that folder. Without it such a run
 * uses the app's own profile, the one of the installed app. A value already in `env` wins.
 */
export function profileSeam(env) {
  if (!env.VST_USER_DATA || env.WEBVIEW2_USER_DATA_FOLDER) return {};
  return { WEBVIEW2_USER_DATA_FOLDER: `${resolve(env.VST_USER_DATA)}.webview2` };
}

/**
 * Runs in the page. Answers each command that opens a window of its own, so no click of a driver
 * puts a picker, a save dialog, a notification or an installer on the desktop.
 * `__TAURI_INTERNALS__.invoke` is read-only, so the stub sits on the `fetch` that carries each
 * command. `open_url` and `open_folder` pass: the shell logs them (`openSeams`).
 */
export function stubNativeWindows({ exportsToFolder }) {
  if (window.__vstNative) return;
  const IPC = "http://ipc.localhost/";
  const answers = { pick_video: null, pick_videos: [], pick_text_file: null, pick_folder: null, update_install: null };
  if (!exportsToFolder) answers.save_export = null;
  const calls = [];
  const notifications = [];
  const real = window.fetch.bind(window);
  const reply = (value, outcome) => new Response(JSON.stringify(value), { headers: { "content-type": "application/json", "Tauri-Response": outcome } });
  window.fetch = (input, init) => {
    const url = typeof input === "string" ? input : (input.url ?? String(input));
    if (!url.startsWith(IPC)) return real(input, init);
    const command = decodeURIComponent(url.slice(IPC.length));
    if (Object.hasOwn(answers, command) || command.startsWith("plugin:dialog|") || command.startsWith("plugin:notification|")) {
      calls.push(command);
      return Promise.resolve(reply(answers[command] ?? null, "ok"));
    }
    // A rejected fetch moves Tauri to postMessage for good, past this stub.
    return real(input, init).catch((error) => reply(String(error), "error"));
  };
  class RecordedNotification {
    static get permission() {
      return "granted";
    }
    // The notification plugin assigns this after the page loads.
    static set permission(_) {}
    static requestPermission() {
      return Promise.resolve("granted");
    }
    constructor(title, options) {
      notifications.push({ title, body: options?.body ?? "" });
    }
  }
  window.Notification = RecordedNotification;
  window.__vstNative = { calls, notifications, Notification: RecordedNotification };
}

/**
 * Runs in the page, before a driver clicks anything. Null when a command goes through the stub, or
 * what is wrong. It asks for a command that no plugin has, so nothing opens if the stub is absent.
 */
export async function proveNativeStubs() {
  const stub = window.__vstNative;
  if (!stub) return "the page has no stub";
  if (window.Notification !== stub.Notification) return "window.Notification is not the stub";
  const canary = "plugin:dialog|vst_stub_proof";
  try {
    await window.__TAURI_INTERNALS__.invoke(canary);
    await window.__TAURI_INTERNALS__.invoke("backend_info");
  } catch (error) {
    return `a command failed: ${error}`;
  }
  return stub.calls.includes(canary) ? null : "a command did not go through the stub";
}
