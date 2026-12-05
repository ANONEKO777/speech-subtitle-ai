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
