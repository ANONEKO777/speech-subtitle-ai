//! One window per data folder. A second launch brings the first window forward and ends, so two
//! windows never start two backends on one queue. The backend also locks the folder
//! (`backend/core/data_lock.py`).

use std::ffi::OsString;
use std::hash::{DefaultHasher, Hash, Hasher};
use std::path::{Path, PathBuf};
use tauri::{AppHandle, Manager, Runtime};

/// The identifier the single-instance plugin goes by. A run on a data folder of its own
/// (`VST_USER_DATA`, which the drivers set) gets one of its own, so it never hands over to the
/// window of another folder, such as the person's installed app.
pub fn identifier(base: &str, own_folder: Option<OsString>) -> String {
    let Some(folder) = own_folder.filter(|f| !f.is_empty()) else {
        return base.to_owned();
    };
    let folder = Path::new(&folder);
    // Not `canonicalize`: the folder may not exist at the first launch and exist at the second.
    let full: PathBuf = std::path::absolute(folder).unwrap_or_else(|_| folder.to_path_buf()).components().collect();
    let mut name = full.to_string_lossy().into_owned();
    if cfg!(windows) {
        name = name.to_lowercase();
    }
    let mut hasher = DefaultHasher::new();
    name.hash(&mut hasher);
    format!("{base}.data-{:016x}", hasher.finish())
}

/// Brings the window of this process forward, as a second launch asks.
pub fn show_window<R: Runtime>(app: &AppHandle<R>) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const BASE: &str = "app.example";

    fn of(folder: &str) -> String {
        identifier(BASE, Some(folder.into()))
    }

    #[test]
    fn the_default_data_folder_keeps_the_identifier_of_the_app() {
        assert_eq!(identifier(BASE, None), BASE);
        assert_eq!(of(""), BASE);
    }

    #[test]
    fn a_run_on_its_own_folder_does_not_hand_over_to_the_app_or_to_another_folder() {
        let one = of("/work/one");

        assert!(one.starts_with("app.example.data-"), "{one}");
        assert_ne!(one, of("/work/two"));
    }

    #[test]
    fn the_same_folder_written_another_way_is_the_same_window() {
        assert_eq!(of("/work/one"), of("/work/one/"));
        assert_eq!(of("/work/one"), of("/work/./one"));
        if cfg!(windows) {
            assert_eq!(of(r"C:\Work\One"), of("c:/work/one/"));
        }
    }
}
