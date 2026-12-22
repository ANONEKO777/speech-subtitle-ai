mod appicon;
mod folders;
#[cfg(unix)]
mod group;
mod instance;
mod links;
mod notice;
mod platform;
mod sidecar;
mod updater;
#[cfg(windows)]
mod webview_log;

use appicon::AppIcon;
use folders::Folders;
use notice::Said;

use sidecar::{Backend, BackendState};
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::sync::{LazyLock, Mutex};
use tauri::{AppHandle, DragDropEvent, Manager, RunEvent, WindowEvent};
use tauri_plugin_dialog::DialogExt;

#[tauri::command]
fn backend_info(state: tauri::State<'_, BackendState>) -> Option<Backend> {
    state.ready()
}

/// Why the backend did not start or ended, when the window was not listening yet to `backend-failed`.
#[tauri::command]
fn backend_failure(state: tauri::State<'_, BackendState>) -> Option<Said> {
    state.failure()
}

#[tauri::command]
fn backend_ended(state: tauri::State<'_, BackendState>) -> bool {
    state.ended()
}

/// The extensions the backend takes as media (`tests/test_media.py` keeps the two equal). They also
/// bound which files the page may have served, so only media belongs in the list.
static MEDIA: LazyLock<Vec<&'static str>> =
    LazyLock::new(|| serde_json::from_str(include_str!("../../media-extensions.json")).expect("media-extensions.json is a list of extensions"));

/// Paths the user chose in the native dialog, which this process opened itself.
#[derive(Default)]
struct Picked(Mutex<HashSet<PathBuf>>);

fn allow(app: &AppHandle, path: &Path) -> Result<(), Said> {
    app.asset_protocol_scope().allow_file(path).map_err(Said::plain)
}

/// Opens the native file dialog and lets the asset protocol serve the one file picked. The dialog
/// runs here, not in the page, so a page script cannot forge a pick. The page gives only the
/// filter's name, in the language of the window.
#[tauri::command]
async fn pick_video(app: AppHandle, picked: tauri::State<'_, Picked>, folders: tauri::State<'_, Folders>, filter_name: String) -> Result<Option<String>, Said> {
    let Some(file) = app
        .dialog()
        .file()
        .add_filter(filter_name, &MEDIA)
        .blocking_pick_file()
    else {
        return Ok(None);
    };
    let path = file.into_path().map_err(Said::plain)?;
    allow(&app, &path)?;
    folders.chose(&path).map_err(Said::plain)?;
    picked.0.lock().unwrap().insert(path.clone());
    Ok(Some(path.to_string_lossy().into_owned()))
}

/// Opens the native file dialog for several files and returns their paths. The backend reads
/// them itself when they are queued, so nothing is added to the asset scope here.
#[tauri::command]
async fn pick_videos(app: AppHandle, folders: tauri::State<'_, Folders>, filter_name: String) -> Result<Vec<String>, Said> {
    let files = app
        .dialog()
        .file()
        .add_filter(filter_name, &MEDIA)
        .blocking_pick_files()
        .unwrap_or_default();
    files
        .into_iter()
        .map(|f| {
            let path = f.into_path().map_err(Said::plain)?;
            folders.chose(&path).map_err(Said::plain)?;
            Ok(path.to_string_lossy().into_owned())
        })
        .collect()
}

/// Lets the asset protocol serve a path typed into the import box. The path must be a file the
/// user picked, or an existing regular file whose real path (symlinks followed) has a media
/// extension, so a page script cannot widen the scope to documents, keys or other data.
#[tauri::command]
fn allow_video(app: AppHandle, picked: tauri::State<'_, Picked>, folders: tauri::State<'_, Folders>, path: String) -> Result<(), Said> {
    let path = PathBuf::from(path);
    if !picked.0.lock().unwrap().contains(&path) {
        check_media(&folders, &path)?;
    }
    allow(&app, &path)
}

/// Whether a path the page gave is a video or audio file that may be served.
fn check_media(folders: &Folders, path: &Path) -> Result<(), Said> {
    let shown = path.display().to_string();
    if !folders.may_resolve(path) {
        return Err(notice::FILE_NETWORK_NOT_PICKED.with(&[("path", &shown)]));
    }
    let real = path
        .canonicalize()
        .map_err(|e| notice::FILE_UNREADABLE.with(&[("path", &shown), ("error", &e.to_string())]))?;
    let media = real
        .extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| MEDIA.iter().any(|m| m.eq_ignore_ascii_case(e)));
    if !real.is_file() || !media {
        return Err(notice::FILE_NOT_MEDIA.with(&[("path", &shown)]));
    }
    Ok(())
}

/// A file name with no folders in it, so the dialog's suggestion and the test folder below stay in
/// one directory.
fn plain_name(name: &str) -> Result<String, Said> {
    Path::new(name)
        .file_name()
        .and_then(|n| n.to_str())
        .filter(|n| !n.is_empty())
        .map(str::to_owned)
        .ok_or_else(|| notice::FILE_BAD_NAME.with(&[("name", &format!("{name:?}"))]))
}

/// Opens the native save dialog and writes `content` to the file chosen, as UTF-8. The dialog runs
/// here, not in the page, so a page script cannot choose a path. Returns the path written, or None
/// when the person cancelled. In a developer build with `VST_EXPORT_DIR` set the file goes there
/// under `name` with no dialog, which is how the automated drivers collect exports.
#[tauri::command]
async fn save_export(app: AppHandle, folders: tauri::State<'_, Folders>, name: String, content: String) -> Result<Option<String>, Said> {
    let name = plain_name(&name)?;
    let path = if let Some(dir) = folders::export_override() {
        dir.join(&name)
    } else {
        let ext = Path::new(&name).extension().and_then(|e| e.to_str()).unwrap_or("txt").to_owned();
        let Some(file) = app
            .dialog()
            .file()
            .set_file_name(&name)
            .add_filter(ext.to_uppercase(), &[ext.as_str()])
            .blocking_save_file()
        else {
            return Ok(None);
        };
        file.into_path().map_err(Said::plain)?
    };
    folders::write_whole(&path, content.as_bytes()).map_err(|e| {
        notice::FILE_UNWRITABLE.with(&[("path", &path.display().to_string()), ("error", &e.to_string())])
    })?;
    folders.wrote(&path);
    Ok(Some(path.to_string_lossy().into_owned()))
}

/// What `pick_text_file` read: the file's name without its extension, and its text.
#[derive(serde::Serialize)]
struct TextFile {
    name: String,
    text: String,
}

/// The most a term list file may hold, which is what the backend accepts to import.
const TEXT_FILE_MAX: u64 = 4_000_000;

/// Opens the native file dialog for one CSV, JSON or text file and returns its name and its text,
/// read as UTF-8, or None when the person cancelled. The dialog runs here, not in the page, so a
/// page script cannot name a file to read. `filter_name` names the file filter in the window's language.
#[tauri::command]
async fn pick_text_file(app: AppHandle, folders: tauri::State<'_, Folders>, filter_name: String) -> Result<Option<TextFile>, Said> {
    let Some(file) = app
        .dialog()
        .file()
        .add_filter(filter_name, &["csv", "json", "txt"])
        .blocking_pick_file()
    else {
        return Ok(None);
    };
    let path = file.into_path().map_err(Said::plain)?;
    folders.chose(&path).map_err(Said::plain)?;
    let shown = path.display().to_string();
    let unreadable = |error: String| notice::FILE_UNREADABLE.with(&[("path", &shown), ("error", &error)]);
    let size = std::fs::metadata(&path).map_err(|e| unreadable(e.to_string()))?.len();
    if size > TEXT_FILE_MAX {
        return Err(unreadable(format!("the file is larger than {TEXT_FILE_MAX} bytes")));
    }
    let bytes = std::fs::read(&path).map_err(|e| unreadable(e.to_string()))?;
    let text = String::from_utf8(bytes).map_err(|e| unreadable(e.to_string()))?;
    let name = path.file_stem().and_then(|n| n.to_str()).unwrap_or_default().to_owned();
    Ok(Some(TextFile { name, text }))
}

/// Opens the native folder dialog and returns the folder picked, or None when the person cancelled.
/// The dialog runs here, not in the page, so a page script cannot forge a pick.
#[tauri::command]
async fn pick_folder(app: AppHandle, folders: tauri::State<'_, Folders>) -> Result<Option<String>, Said> {
    let Some(folder) = app.dialog().file().blocking_pick_folder() else {
        return Ok(None);
    };
    let path = folder.into_path().map_err(Said::plain)?;
    folders.picked(&path).map_err(Said::plain)?;
    Ok(Some(path.to_string_lossy().into_owned()))
}

/// Shows a file in the file manager (selected), or opens a folder. The path must be a file this process
/// wrote, or lie in the app's screenshot and export folders or a folder the person picked, so a
/// page script cannot open or reveal anything else.
/// With `VST_OPEN_FOLDER_LOG` set (the e2e drivers do), the resolved path is appended to that file
/// and no file manager window opens.
#[tauri::command]
fn open_folder(folders: tauri::State<'_, Folders>, path: String) -> Result<(), Said> {
    let path = PathBuf::from(path);
    let Some(path) = folders.allowed(&path) else {
        return Err(notice::FOLDER_NOT_OURS.with(&[("path", &path.display().to_string())]));
    };
    let shown = PathBuf::from(path.to_string_lossy().trim_start_matches(r"\\?\"));
    if let Some(log) = std::env::var_os("VST_OPEN_FOLDER_LOG") {
        use std::io::Write;
        let mut file = std::fs::OpenOptions::new().create(true).append(true).open(log).map_err(Said::plain)?;
        return writeln!(file, "{}", shown.display()).map_err(Said::plain);
    }
    if !path.exists() {
        return Err(notice::FOLDER_MISSING.with(&[("path", &path.display().to_string())]));
    }
    reveal_launch(&shown, &path).spawn().map_err(Said::plain)
}

/// What to start to show `shown`: the file selected, or the folder opened. `on_disk` is the resolved path, the one to ask whether it is a file.
fn reveal_launch(shown: &Path, on_disk: &Path) -> platform::Launch {
    platform::here::reveal(shown, on_disk.is_file())
}

/// Opens an https address in the default browser. Only a host the license pages already link to
/// (see `links`), so the page cannot start a program or send the person to a site of its choice.
/// With `VST_OPEN_URL_LOG` set (the e2e drivers do), the address is appended to that file and no
/// browser starts.
#[tauri::command]
fn open_url(url: String) -> Result<(), Said> {
    links::open(&url, std::env::var_os("VST_OPEN_URL_LOG").map(PathBuf::from).as_deref())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(windows)]
    #[test]
    fn a_typed_network_video_nobody_chose_is_refused_without_being_looked_up() {
        let data = std::env::temp_dir().join(format!("vst-typed-{}", std::process::id()));

        let refused = check_media(&Folders::new(data), Path::new(r"\\vst-nowhere.invalid\share\a.mp4")).unwrap_err();

        // Looking it up would have failed too, as unreadable.
        assert_eq!(refused.notices[0].code, "shell.file.networkNotPicked");
    }

    #[test]
    fn a_file_the_batch_can_finish_can_be_opened_and_a_file_that_is_not_media_is_refused() {
        let dir = std::env::temp_dir().join(format!("vst-media-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let folders = Folders::new(dir.join("data"));
        let opens = |name: &str| {
            let file = dir.join(name);
            std::fs::write(&file, b"x").unwrap();
            check_media(&folders, &file).map_err(|said| said.notices[0].code.clone())
        };

        let media = ["a.mp4", "a.mp3", "a.flac", "a.ts", "a.wmv", "a.ogg", "a.WMV"].map(&opens);
        let other = ["a.txt", "a.json", "a.html", "a.exe", "a.mp4.txt", "id_rsa"].map(&opens);
        std::fs::remove_dir_all(&dir).unwrap();

        assert!(media.iter().all(Result::is_ok), "{media:?}");
        assert!(other.iter().all(|r| r.as_ref().is_err_and(|code| code == "shell.file.notMedia")), "{other:?}");
    }

    #[test]
    fn an_empty_file_name_is_refused_with_a_code_and_folders_are_dropped() {
        let refused = plain_name("").unwrap_err();

        assert_eq!(refused.notices[0].code, "shell.file.badName");
        assert_eq!(refused.message, "\"\" is not a file name");
        assert_eq!(plain_name("a/b.srt").unwrap(), "b.srt");
    }

    #[test]
    fn a_file_is_revealed_selected_and_a_folder_is_opened() {
        let dir = std::env::temp_dir().join(format!("vst-reveal-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("out.srt");
        std::fs::write(&file, b"x").unwrap();

        let as_file = reveal_launch(&file, &file);
        let as_dir = reveal_launch(&dir, &dir);
        std::fs::remove_dir_all(&dir).unwrap();

        assert_eq!(as_file, platform::reveal(platform::Os::CURRENT, &file, true));
        assert_eq!(as_dir, platform::reveal(platform::Os::CURRENT, &dir, false));
        if matches!(platform::Os::CURRENT, platform::Os::Linux | platform::Os::Other) {
            assert_eq!(as_file, as_dir, "a file manager that cannot select opens the folder that holds the file");
        } else {
            assert_ne!(as_file, as_dir);
        }
    }
}

pub fn run() {
    let mut context = tauri::generate_context!();
    instance::separate(context.config_mut(), std::env::var_os("VST_USER_DATA"));
    let app = tauri::Builder::default()
        // First, so a second launch ends before anything else is set up.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| instance::show_window(app)))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(BackendState::default())
        .manage(Picked::default())
        .manage(updater::Pending::default())
        .manage(Folders::new(folders::user_data()))
        .manage(AppIcon::new(folders::user_data()))
        .invoke_handler(tauri::generate_handler![backend_info, backend_failure, backend_ended, pick_video, allow_video, save_export, pick_text_file, pick_folder, open_folder, open_url, pick_videos, updater::update_build_info, updater::update_check, updater::update_download, updater::update_install, appicon::app_icon, appicon::set_app_icon])
        .setup(|app| {
            sidecar::start(app.handle().clone());
            #[cfg(windows)]
            if let Some(window) = app.get_webview_window("main") {
                webview_log::watch(&window, folders::user_data());
            }
            Ok(())
        })
        .on_window_event(|window, event| match event {
            WindowEvent::CloseRequested { .. } => window.state::<BackendState>().stop(),
            // A drop is the person's own choice, as a dialog is.
            WindowEvent::DragDrop(DragDropEvent::Drop { paths, .. }) => {
                for path in paths {
                    if let Err(error) = window.state::<Folders>().chose(path) {
                        eprintln!("could not remember a dropped network path: {error}");
                    }
                }
            }
            _ => {}
        })
        .build(context)
        .expect("failed to build the app");
    app.run(|handle, event| match event {
        // After the launch, which is also where Tauri sets a developer build's Dock icon.
        RunEvent::Ready => appicon::restore(handle.clone()),
        RunEvent::Exit => handle.state::<BackendState>().stop(),
        _ => {}
    });
}
