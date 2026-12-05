//! One window per data folder. A second launch brings the first window forward and ends, so two
//! windows never start two backends on one queue. The backend also locks the folder
//! (`backend/core/data_lock.py`).

use std::ffi::OsString;
use std::path::{Path, PathBuf};
use tauri::utils::config::{AppDirectoriesOverride, AppDirectoryOverrides};
use tauri::{AppHandle, Config, Manager, Runtime};

/// The identifier the single-instance plugin goes by. A run on a data folder of its own
/// (`VST_USER_DATA`, which the drivers set) gets one of its own, so it never hands over to the
/// window of another folder, such as the person's installed app.
fn identifier(base: &str, own_folder: Option<OsString>) -> String {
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
    format!("{base}.data-{:016x}", fnv1a(name.as_bytes()))
}

/// 64-bit FNV-1a. A window of an older build and one of a newer build must name a folder alike, and
/// the standard library's hasher may change between Rust releases.
fn fnv1a(bytes: &[u8]) -> u64 {
    bytes.iter().fold(0xcbf2_9ce4_8422_2325, |hash, byte| (hash ^ u64::from(*byte)).wrapping_mul(0x0100_0000_01b3))
}

/// Gives a run on a data folder of its own the identifier above, and leaves its webview profile
/// (`app_local_data_dir`) where the app's is. The person's preferences stay, and no empty folder is
/// made for each data folder.
pub fn separate(config: &mut Config, own_folder: Option<OsString>) {
    let base = config.identifier.clone();
    let own = identifier(&base, own_folder);
    if own == base {
        return;
    }
    config.app.app_directories_override = Some(AppDirectoriesOverride::Directories(AppDirectoryOverrides {
        local_data: Some(Path::new("$LOCALDATA").join(base)),
        ..Default::default()
    }));
    config.identifier = own;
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
    use tauri::test::{mock_builder, mock_context, noop_assets};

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

    fn profile_folder(own_folder: Option<&str>) -> PathBuf {
        let mut context = mock_context(noop_assets());
        context.config_mut().identifier = BASE.into();
        separate(context.config_mut(), own_folder.map(OsString::from));
        let app = mock_builder().build(context).expect("a mock app");
        app.path().app_local_data_dir().expect("a local data folder")
    }

    #[test]
    fn a_run_on_its_own_folder_keeps_the_webview_profile_of_the_app() {
        assert_eq!(profile_folder(Some("/work/one")), profile_folder(None));
    }

    #[test]
    fn the_name_of_a_folder_is_the_same_in_every_build() {
        let (folder, name) = if cfg!(windows) {
            (r"C:\Work\One", "app.example.data-54529463da8ce50d")
        } else {
            ("/Work/One", "app.example.data-9204675017934218")
        };

        assert_eq!(of(folder), name);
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
