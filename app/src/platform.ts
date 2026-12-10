import { sep } from "@tauri-apps/api/path";

export type ShellOs = "windows" | "macos" | "linux";

/**
 * The system the shell runs on. The shell tells the window its path separator (`\` on Windows, `/`
 * elsewhere), so no backend call is needed; a `/` system is Linux when its web view (WebKitGTK) says
 * so, and a Mac otherwise. Outside the shell (a browser tab, a test) there is no separator and the
 * window speaks as it did on Windows.
 */
export function shellOs(): ShellOs {
  try {
    if (sep() !== "/") return "windows";
  } catch {
    return "windows";
  }
  return /\bLinux\b/.test(navigator.userAgent) ? "linux" : "macos";
}

/** True in the Mac build. */
export function isMacShell(): boolean {
  return shellOs() === "macos";
}

/** True in the Linux build. */
export function isLinuxShell(): boolean {
  return shellOs() === "linux";
}
