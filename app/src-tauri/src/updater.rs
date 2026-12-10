//! Update check, download and install. The window calls `update_check` at start, at most once a day
//! and only when the person left that on, and from the settings page. Nothing installs without a click.
//! The endpoint comes from `plugins.updater.endpoints` in tauri.conf.json. `VST_UPDATE_URL` replaces
//! it (the e2e drivers do); the signature is still checked against the configured public key.

use serde::Serialize;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager, Runtime};
use tauri_plugin_updater::{Error, Update, UpdaterExt};

use crate::notice::{self, Said, Template};
use crate::platform;
use crate::sidecar::{self, BackendState};

const CHECK_TIMEOUT: Duration = Duration::from_secs(10);
/// A download is cut off when no data arrives for this long. The whole transfer has no limit, so a
/// slow but moving connection still finishes.
const STALL_LIMIT: Duration = Duration::from_secs(30);
#[derive(Default)]
pub struct Pending(Mutex<Option<Staged>>);

struct Staged {
    update: Update,
    bytes: Option<Vec<u8>>,
}

#[derive(Serialize)]
#[serde(tag = "state", rename_all = "camelCase")]
pub enum Checked {
    UpToDate { current: String },
    Available { current: String, version: String, notes: Option<String> },
}

fn plain(os: platform::Os, error: &Error) -> &'static Template {
    // These send the person to the project page, and what to download there differs.
    let by_hand = |elsewhere: &'static Template, mac: &'static Template| if os == platform::Os::MacOs { mac } else { elsewhere };
    let not_info = || by_hand(&notice::UPDATE_NOT_INFO, &notice::UPDATE_NOT_INFO_MAC);
    match error {
        Error::EmptyEndpoints => &notice::UPDATE_NO_SOURCE,
        Error::Reqwest(e) if e.is_timeout() => &notice::UPDATE_TIMEOUT,
        Error::Reqwest(e) if e.is_decode() => not_info(),
        Error::Reqwest(_) | Error::Network(_) => &notice::UPDATE_UNREACHABLE,
        Error::ReleaseNotFound
        | Error::Serialization(_)
        | Error::Semver(_)
        | Error::TargetNotFound(_)
        | Error::TargetsNotFound(_) => not_info(),
        Error::Minisign(_)
        | Error::Base64(_)
        | Error::SignatureUtf8(_)
        | Error::MissingSignedVersion
        | Error::SignedVersionMismatch { .. } => by_hand(&notice::UPDATE_BAD_SIGNATURE, &notice::UPDATE_BAD_SIGNATURE_MAC),
        _ => by_hand(&notice::UPDATE_INCOMPLETE, &notice::UPDATE_INCOMPLETE_MAC),
    }
}

fn failed(error: Error) -> Said {
    plain(platform::Os::CURRENT, &error).say()
}

fn endpoint_override() -> Result<Option<url::Url>, Said> {
    let Some(raw) = std::env::var_os("VST_UPDATE_URL") else {
        return Ok(None);
    };
    raw.to_string_lossy().parse().map(Some).map_err(|_| notice::UPDATE_BAD_URL.say())
}

/// Told before anything is fetched: a system with no update artifacts, and a copy of the Mac app that
/// cannot be replaced where it runs.
fn ensure_supported() -> Result<(), Said> {
    can_update(platform::here::updates_supported(), platform::here::must_move_to_applications())
}

fn can_update(supported: bool, must_move: bool) -> Result<(), Said> {
    if !supported {
        Err(notice::UPDATE_UNSUPPORTED.say())
    } else if must_move {
        Err(notice::UPDATE_MOVE_TO_APPLICATIONS.say())
    } else {
        Ok(())
    }
}

#[derive(Serialize, Debug, PartialEq, Eq)]
pub struct BuildInfo {
    supported: bool,
    current: String,
}

/// Whether this build can update itself, and its version, so the window knows without going online.
#[tauri::command]
pub fn update_build_info<R: Runtime>(app: AppHandle<R>) -> BuildInfo {
    build_info(platform::Os::CURRENT, app.package_info().version.to_string())
}

fn build_info(os: platform::Os, current: String) -> BuildInfo {
    BuildInfo { supported: platform::updates_supported(os), current }
}

#[tauri::command]
pub async fn update_check<R: Runtime>(app: AppHandle<R>, pending: tauri::State<'_, Pending>) -> Result<Checked, Said> {
    ensure_supported()?;
    let handle = app.clone();
    // The updater runs this once the installer is on disk, just before it asks Windows to start it.
    // It replaces the plugin's own step there, which hides every window although that start can fail.
    let mut builder = app
        .updater_builder()
        .timeout(CHECK_TIMEOUT)
        .on_before_exit(move || handle.state::<BackendState>().stop());
    if let Some(url) = endpoint_override()? {
        builder = builder.endpoints(vec![url]).map_err(failed)?;
    }
    let updater = builder.build().map_err(failed)?;
    let current = app.package_info().version.to_string();
    let found = updater.check().await.map_err(failed)?;
    let mut slot = pending.0.lock().map_err(Said::plain)?;
    match found {
        None => {
            *slot = None;
            Ok(Checked::UpToDate { current })
        }
        Some(update) => {
            let seen = Checked::Available { current, version: update.version.clone(), notes: update.body.clone() };
            *slot = Some(Staged { update, bytes: None });
            Ok(seen)
        }
    }
}

/// Downloads the announced installer and checks its signature against the configured public key.
/// Nothing is installed.
#[tauri::command]
pub async fn update_download(pending: tauri::State<'_, Pending>) -> Result<(), Said> {
    let mut update = {
        let slot = pending.0.lock().map_err(Said::plain)?;
        slot.as_ref().ok_or_else(|| notice::UPDATE_CHECK_FIRST.say())?.update.clone()
    };
    update.timeout = None;
    let last_data = Arc::new(Mutex::new(Instant::now()));
    let touch = Arc::clone(&last_data);
    let download = update.download(
        move |_, _| {
            if let Ok(mut at) = touch.lock() {
                *at = Instant::now();
            }
        },
        || {},
    );
    let bytes = tokio::select! {
        done = download => done.map_err(failed)?,
        () = stalled(&last_data, STALL_LIMIT) => return Err(notice::UPDATE_STALLED.say()),
    };
    let mut slot = pending.0.lock().map_err(Said::plain)?;
    *slot = Some(Staged { update, bytes: Some(bytes) });
    Ok(())
}

/// Resolves once `limit` has passed since the time in `last_data` was last refreshed.
async fn stalled(last_data: &Mutex<Instant>, limit: Duration) {
    loop {
        let idle = last_data.lock().map(|at| at.elapsed()).unwrap_or(limit);
        if idle >= limit {
            return;
        }
        tokio::time::sleep(limit - idle).await;
    }
}

/// Installs what was downloaded. On Windows that starts the installer, which closes this app: the
/// backend runs until the installer is about to start (see `update_check`). On a Mac the app's files
/// are swapped here, so the backend, which runs from inside them, stops first, and the app then starts
/// again. Either way the backend is started again when the install fails.
#[tauri::command]
pub fn update_install<R: Runtime>(app: AppHandle<R>, pending: tauri::State<'_, Pending>) -> Result<(), Said> {
    let slot = pending.0.lock().map_err(Said::plain)?;
    let Some(Staged { update, bytes: Some(bytes) }) = slot.as_ref() else {
        return Err(notice::UPDATE_NOT_DOWNLOADED.say());
    };
    let replaces_itself = platform::here::replaces_itself();
    if replaces_itself {
        app.state::<BackendState>().stop();
    }
    update.install(bytes).map_err(|error| {
        sidecar::revive(&app);
        failed(error)
    })?;
    // The Windows installer ends this process inside `install`.
    if replaces_itself {
        app.request_restart();
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[cfg(any(target_os = "macos", target_os = "linux"))]
    use std::path::PathBuf;

    /// A test program that builds the mock app imports `TaskDialogIndirect`, which only version 6 of
    /// the common controls has. This asks the linker for the manifest line the app itself gets from
    /// tauri-build; without it Windows does not start the test program (0xc0000139).
    #[cfg(all(windows, target_env = "msvc"))]
    #[used]
    #[link_section = ".drectve"]
    static COMMON_CONTROLS: [u8; 168] = *b" /MANIFESTDEPENDENCY:\"type='win32' name='Microsoft.Windows.Common-Controls' version='6.0.0.0' processorArchitecture='*' publicKeyToken='6595b64144ccf1df' language='*'\" ";

    #[test]
    fn each_library_failure_gets_its_own_sentence_without_the_library_wording() {
        let html = serde_json::from_str::<serde_json::Value>("<html>sign in</html>").unwrap_err();
        for (error, code) in [
            (Error::EmptyEndpoints, "shell.update.noSource"),
            (Error::ReleaseNotFound, "shell.update.notUpdateInfo"),
            (Error::Serialization(html), "shell.update.notUpdateInfo"),
            (Error::Network("Download request failed with status: 404".into()), "shell.update.unreachable"),
            (Error::SignatureUtf8("x".into()), "shell.update.badSignature"),
            (Error::MissingSignedVersion, "shell.update.badSignature"),
            (Error::SignedVersionMismatch { signed: "0.1.0".into(), announced: "0.2.0".into() }, "shell.update.badSignature"),
            (Error::UnsupportedArch, "shell.update.incomplete"),
        ] {
            let said = plain(platform::Os::Windows, &error).say();
            assert_eq!(said.notices.iter().map(|n| n.code.as_str()).collect::<Vec<_>>(), [code]);
            let text = said.message;
            assert!(!text.contains("JSON") && !text.contains("expected") && !text.contains("404"), "{text}");
        }
    }

    #[cfg(not(any(windows, target_os = "macos", target_os = "linux")))]
    #[test]
    fn the_update_check_command_refuses_before_it_reaches_the_network_on_a_system_without_updates() {
        let app = tauri::test::mock_builder()
            .manage(Pending::default())
            .build(tauri::test::mock_context(tauri::test::noop_assets()))
            .unwrap();
        let handle = app.handle().clone();

        let answer = tauri::async_runtime::block_on(update_check(handle.clone(), handle.state::<Pending>()));

        assert_eq!(answer.err(), Some(notice::UPDATE_UNSUPPORTED.say()));
    }

    #[test]
    fn the_build_info_names_the_version_and_whether_this_system_has_updates() {
        let info = |os| serde_json::to_value(build_info(os, "0.2.0".into())).unwrap();
        assert_eq!(info(platform::Os::Windows), serde_json::json!({ "supported": true, "current": "0.2.0" }));
        assert_eq!(info(platform::Os::MacOs), serde_json::json!({ "supported": true, "current": "0.2.0" }));
        assert_eq!(info(platform::Os::Linux), serde_json::json!({ "supported": true, "current": "0.2.0" }));
        assert_eq!(info(platform::Os::Other), serde_json::json!({ "supported": false, "current": "0.2.0" }));
    }

    /// A throwaway key, and its signature of `NOT_A_PROGRAM` as version 9.9.0 (`tests/minisign_support.py`).
    #[cfg(windows)]
    const TEST_PUBKEY: &str = "dW50cnVzdGVkIGNvbW1lbnQ6IG1pbmlzaWduIHB1YmxpYyBrZXk6IFgKUldRUklqTkVWV1ozaU9wS2JHUGluRklLdnZWUWV4TXV4Zm1WUjNhdXZyNTdra0llNm1rVVJ0SXMK";
    #[cfg(windows)]
    const TEST_SIGNATURE: &str = "dW50cnVzdGVkIGNvbW1lbnQ6IHNpZ25hdHVyZSBmcm9tIHRhdXJpIHNlY3JldCBrZXkKUlVRUklqTkVWV1ozaUJqQjZoKzRKK1JHL3RnTkl5VFpQZUgvOWN6L2hMWjVWQngrSm82Uzk3YVBzQS81bm9XbFg5bTRZS3J2c3d4V3M0RmIyZURXckUzWXpZSW81bElaRXdNPQp0cnVzdGVkIGNvbW1lbnQ6IHRpbWVzdGFtcDoxCWZpbGU6eAl2ZXJzaW9uOjkuOS4wCkdrQlg0Sm1ITUl6UnhCZmQ4ZWhkWGpBRFZERlgyN1lrQXdORXNFQzFQNlkyOUNEZkUxSkhTbEc4VUF2ekMvVDZVTzFVdDZ1aFlOejhValdnZXRNVUFBPT0K";
    #[cfg(windows)]
    const NOT_A_PROGRAM: &[u8] = b"signed, but not a program";
    /// The first bytes of an MSI and nothing else of one, signed with the same key. The updater takes
    /// it for an MSI, so it gets as far as asking Windows to start `msiexec`.
    #[cfg(windows)]
    const NOT_AN_INSTALLER: &[u8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 signed, but not an installer";
    #[cfg(windows)]
    const NOT_AN_INSTALLER_SIGNATURE: &str = "dW50cnVzdGVkIGNvbW1lbnQ6IHNpZ25hdHVyZSBmcm9tIHRhdXJpIHNlY3JldCBrZXkKUlVRUklqTkVWV1ozaU5IbWJqWWoxck5vb2FTQVlNdHZ1SWJLcWYwVWM3c0Z3OHI5UlZxY1FLNER5NGhzdHpOZ1hSUEtHcytWREZzNWtxZlFnL2tnSnpCcVh3V1VEWWtIQXdNPQp0cnVzdGVkIGNvbW1lbnQ6IHRpbWVzdGFtcDoxCWZpbGU6eAl2ZXJzaW9uOjkuOS4wCm5qQkV1NUx6SGl5Mmhac1J4UkNkTXBBSEhwY3VrMDJLb21LZjBkc3JNS3QvSksvcnVEbG50WWRXRmh3Q0FrNHB6ZjJIVTEzNldpSHJuUWhhRVcwOEFRPT0K";

    /// An update server with one release, 9.9.0, on this machine, whose installer is `installer` with
    /// `signature`. Returns the address of its `latest.json`.
    #[cfg(windows)]
    fn serve_a_release(installer: &'static [u8], signature: &str) -> String {
        use std::io::{Read, Write};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://127.0.0.1:{}", listener.local_addr().unwrap().port());
        let latest = serde_json::json!({
            "version": "9.9.0",
            "platforms": { "windows-x86_64": { "signature": signature, "url": format!("{base}/setup.exe") } },
        })
        .to_string();
        std::thread::spawn(move || {
            for mut stream in listener.incoming().map_while(Result::ok) {
                let mut request = Vec::new();
                let mut byte = [0u8; 1];
                while !request.ends_with(b"\r\n\r\n") && matches!(stream.read(&mut byte), Ok(1)) {
                    request.push(byte[0]);
                }
                let body = if request.starts_with(b"GET /latest.json ") { latest.as_bytes() } else { installer };
                let _ = write!(stream, "HTTP/1.1 200 OK\r\ncontent-length: {}\r\nconnection: close\r\n\r\n", body.len());
                let _ = stream.write_all(body);
            }
        });
        format!("{base}/latest.json")
    }

    /// A mock app that manages `backend` and has downloaded 9.9.0 from `serve_a_release`. A backend
    /// it starts is this test program, which ends at once on arguments it does not know.
    #[cfg(windows)]
    fn downloaded_with(backend: BackendState, installer: &'static [u8], signature: &str) -> tauri::App<tauri::test::MockRuntime> {
        std::env::set_var("VST_BACKEND_PYTHON", std::env::current_exe().unwrap());
        let mut context = tauri::test::mock_context(tauri::test::noop_assets());
        let config = serde_json::json!({ "pubkey": TEST_PUBKEY, "endpoints": [serve_a_release(installer, signature)], "dangerousInsecureTransportProtocol": true });
        context.config_mut().plugins.0.insert("updater".into(), config);
        let app = tauri::test::mock_builder()
            .plugin(tauri_plugin_updater::Builder::new().build())
            .manage(Pending::default())
            .manage(backend)
            .build(context)
            .unwrap();
        let handle = app.handle().clone();
        tauri::async_runtime::block_on(async {
            update_check(handle.clone(), handle.state::<Pending>()).await.map(drop).unwrap();
            update_download(handle.state::<Pending>()).await.unwrap();
        });
        app
    }

    /// The updater refuses the download as it unpacks it, so nothing is written and nothing starts.
    #[cfg(windows)]
    #[test]
    fn an_install_that_fails_before_the_installer_is_about_to_start_leaves_the_backend_running() {
        let app = downloaded_with(BackendState::holding_a_process(), NOT_A_PROGRAM, TEST_SIGNATURE);
        let handle = app.handle();
        let held = handle.state::<BackendState>().held_process();

        let refused = update_install(handle.clone(), handle.state::<Pending>()).unwrap_err();

        let backend = handle.state::<BackendState>();
        let after = (backend.held_process(), backend.ended());
        backend.stop();
        assert_eq!(refused.notices[0].code, "shell.update.incomplete");
        assert_eq!(after, (held, false), "the backend was stopped for an installer that never started");
    }

    /// No test can have Windows refuse an installer, so this one stops the backend as the updater's
    /// step before that start does.
    #[cfg(windows)]
    #[test]
    fn an_install_that_fails_after_the_backend_was_stopped_starts_a_backend_again() {
        use std::sync::atomic::{AtomicUsize, Ordering};
        use tauri::Listener;
        let app = downloaded_with(BackendState::default(), NOT_A_PROGRAM, TEST_SIGNATURE);
        let handle = app.handle();
        let failures = std::sync::Arc::new(AtomicUsize::new(0));
        let heard = std::sync::Arc::clone(&failures);
        handle.listen("backend-failed", move |_| {
            heard.fetch_add(1, Ordering::SeqCst);
        });
        sidecar::start(handle.clone());
        let backend = handle.state::<BackendState>();
        backend.stop();

        let refused = update_install(handle.clone(), handle.state::<Pending>()).unwrap_err();

        let after = (failures.load(Ordering::SeqCst), backend.held_process().is_some());
        backend.stop();
        assert_eq!(refused.notices[0].code, "shell.update.incomplete");
        assert!(after.0 >= 1, "the next backend was started before the stopped one's thread had ended");
        assert!(after.1, "no backend was started again");
    }

    /// Set for the program of its own that tries the install.
    #[cfg(windows)]
    const ALONE: &str = "VST_TEST_ALONE";
    #[cfg(windows)]
    const TRIED: &str = "the install was tried alone";

    /// The updater runs its step before the start only for bytes it takes for an installer, so this
    /// test serves an MSI's first bytes. Nothing can start: the install is tried in a program of its
    /// own, which Windows lets start no other, and where `msiexec` is looked for there is none.
    #[cfg(windows)]
    #[test]
    fn the_backend_is_stopped_before_windows_is_asked_to_start_the_installer() {
        let temp = std::env::temp_dir().join(format!("vst-installer-start-{}", std::process::id()));
        std::fs::create_dir_all(&temp).unwrap();
        let run = std::process::Command::new(std::env::current_exe().unwrap())
            .args(["updater::tests::an_install_tried_in_a_program_of_its_own", "--exact", "--ignored", "--nocapture"])
            .env(ALONE, "1")
            .env("TMP", &temp)
            .env("TEMP", &temp)
            .output()
            .unwrap();
        let _ = std::fs::remove_dir_all(&temp);
        let said = String::from_utf8_lossy(&run.stdout);
        assert!(run.status.success() && said.contains(TRIED), "{said}{}", String::from_utf8_lossy(&run.stderr));
    }

    /// The other half of the test above, and a test of its own so that it can never start itself.
    #[cfg(windows)]
    #[test]
    #[ignore = "run by the_backend_is_stopped_before_windows_is_asked_to_start_the_installer"]
    fn an_install_tried_in_a_program_of_its_own() {
        if std::env::var_os(ALONE).is_none() {
            return;
        }
        let app = downloaded_with(BackendState::holding_a_process(), NOT_AN_INSTALLER, NOT_AN_INSTALLER_SIGNATURE);
        let handle = app.handle();
        let backend = handle.state::<BackendState>();
        let held = backend.held_process();
        start_no_other_program();
        assert!(std::process::Command::new("cmd").args(["/c", "exit"]).status().is_err(), "a program still starts");
        let nowhere = std::env::temp_dir().join("no-windows-here");
        assert!(!nowhere.exists());
        std::env::set_var("SYSTEMROOT", &nowhere);

        let refused = update_install(handle.clone(), handle.state::<Pending>()).unwrap_err();

        let after = backend.held_process();
        backend.stop();
        assert_eq!(refused.notices[0].code, "shell.update.incomplete");
        assert!(held.is_some());
        assert_ne!(after, held, "Windows was asked to start the installer while the backend still ran");
        println!("{TRIED}");
    }

    /// Puts this process in a job that holds one process, for as long as the process lives.
    #[cfg(windows)]
    fn start_no_other_program() {
        use windows_sys::Win32::System::JobObjects::{
            AssignProcessToJobObject, CreateJobObjectW, JobObjectBasicLimitInformation, SetInformationJobObject,
            JOBOBJECT_BASIC_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_ACTIVE_PROCESS,
        };
        use windows_sys::Win32::System::Threading::GetCurrentProcess;
        // SAFETY: plain Win32 calls with a zeroed, correctly sized info struct. The job handle stays
        // open until the process ends.
        unsafe {
            let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            assert!(!job.is_null());
            let mut limit: JOBOBJECT_BASIC_LIMIT_INFORMATION = std::mem::zeroed();
            limit.LimitFlags = JOB_OBJECT_LIMIT_ACTIVE_PROCESS;
            limit.ActiveProcessLimit = 1;
            let size = std::mem::size_of_val(&limit) as u32;
            assert!(SetInformationJobObject(job, JobObjectBasicLimitInformation, (&raw const limit).cast(), size) != 0);
            assert!(AssignProcessToJobObject(job, GetCurrentProcess()) != 0);
        }
    }

    /// The updater's own install, as the app runs it, on the archive a release serves: it replaces a
    /// copy of the app in a folder of the test's own, and nothing is started. The workflow that builds
    /// the Mac app runs this with that archive, signed with a key made for the run, and then checks
    /// the app it left (.github/workflows/mac-bundle.yml).
    #[cfg(target_os = "macos")]
    #[test]
    #[ignore = "needs the built update archive and a throwaway signature (mac-bundle.yml)"]
    fn the_updater_replaces_an_installed_app_with_the_release_archive() {
        use std::io::{Read, Write};
        let var = |name: &str| std::env::var(name).unwrap_or_else(|_| panic!("{name} is not set"));
        let archive = std::fs::read(var("VST_UPDATE_ARCHIVE")).unwrap();
        let signature = std::fs::read_to_string(format!("{}.sig", var("VST_UPDATE_ARCHIVE"))).unwrap();
        let pubkey = std::fs::read_to_string(var("VST_UPDATE_PUBKEY")).unwrap();
        let version = var("VST_UPDATE_VERSION");
        let installed = PathBuf::from(var("VST_UPDATE_INSTALL_DIR")).join("Yimu.app");
        let exe = installed.join("Contents/MacOS/video-subtitle-translator");
        std::fs::create_dir_all(exe.parent().unwrap()).unwrap();
        std::fs::write(&exe, "the old app").unwrap();
        std::fs::write(installed.join("Contents/only-in-the-old-app"), "old").unwrap();

        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://127.0.0.1:{}", listener.local_addr().unwrap().port());
        let latest = serde_json::json!({
            "version": version,
            "platforms": { "darwin-aarch64": { "signature": signature.trim(), "url": format!("{base}/update.app.tar.gz") } },
        })
        .to_string();
        std::thread::spawn(move || {
            for mut stream in listener.incoming().map_while(Result::ok) {
                let mut request = Vec::new();
                let mut byte = [0u8; 1];
                while !request.ends_with(b"\r\n\r\n") && matches!(stream.read(&mut byte), Ok(1)) {
                    request.push(byte[0]);
                }
                let body = if request.starts_with(b"GET /latest.json ") { latest.as_bytes() } else { &archive };
                let _ = write!(stream, "HTTP/1.1 200 OK\r\ncontent-length: {}\r\nconnection: close\r\n\r\n", body.len());
                let _ = stream.write_all(body);
            }
        });

        let mut context = tauri::test::mock_context(tauri::test::noop_assets());
        context.package_info_mut().version = "0.0.1".parse().unwrap();
        let config = serde_json::json!({ "pubkey": pubkey.trim(), "endpoints": [format!("{base}/latest.json")], "requireSignedVersion": true, "dangerousInsecureTransportProtocol": true });
        context.config_mut().plugins.0.insert("updater".into(), config);
        let app = tauri::test::mock_builder().plugin(tauri_plugin_updater::Builder::new().build()).build(context).unwrap();
        let updater = app.handle().updater_builder().executable_path(&exe).build().unwrap();
        tauri::async_runtime::block_on(async {
            let update = updater.check().await.unwrap().expect("the served version is newer");
            let bytes = update.download(|_, _| {}, || {}).await.unwrap();
            update.install(bytes).unwrap();
        });

        assert!(!installed.join("Contents/only-in-the-old-app").exists(), "the old app is still there");
        assert!(installed.join("Contents/Info.plist").is_file());
        assert!(std::fs::metadata(&exe).unwrap().len() > 1_000_000, "the program is still the old one");
        let sealed = std::process::Command::new("codesign").args(["--verify", "--deep", "--strict"]).arg(&installed).output().unwrap();
        assert!(sealed.status.success(), "{}", String::from_utf8_lossy(&sealed.stderr));
    }

    /// The same on Linux, with the AppImage a release serves: the updater moves the installed file
    /// aside and writes the new AppImage in its place (.github/workflows/linux-bundle.yml).
    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "needs the built AppImage and a throwaway signature (linux-bundle.yml)"]
    fn the_updater_replaces_an_installed_appimage_with_the_release_appimage() {
        use std::io::{Read, Write};
        use std::os::unix::fs::PermissionsExt;
        let var = |name: &str| std::env::var(name).unwrap_or_else(|_| panic!("{name} is not set"));
        let appimage = std::fs::read(var("VST_UPDATE_ARCHIVE")).unwrap();
        let signature = std::fs::read_to_string(format!("{}.sig", var("VST_UPDATE_ARCHIVE"))).unwrap();
        let pubkey = std::fs::read_to_string(var("VST_UPDATE_PUBKEY")).unwrap();
        let version = var("VST_UPDATE_VERSION");
        let installed = PathBuf::from(var("VST_UPDATE_INSTALL_DIR")).join("Yimu.AppImage");
        std::fs::write(&installed, b"\x7fELF the old app").unwrap();
        std::fs::set_permissions(&installed, std::fs::Permissions::from_mode(0o755)).unwrap();

        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://127.0.0.1:{}", listener.local_addr().unwrap().port());
        let latest = serde_json::json!({
            "version": version,
            "platforms": { "linux-x86_64": { "signature": signature.trim(), "url": format!("{base}/Yimu.AppImage") } },
        })
        .to_string();
        let served = appimage.clone();
        std::thread::spawn(move || {
            for mut stream in listener.incoming().map_while(Result::ok) {
                let mut request = Vec::new();
                let mut byte = [0u8; 1];
                while !request.ends_with(b"\r\n\r\n") && matches!(stream.read(&mut byte), Ok(1)) {
                    request.push(byte[0]);
                }
                let body = if request.starts_with(b"GET /latest.json ") { latest.as_bytes() } else { &served };
                let _ = write!(stream, "HTTP/1.1 200 OK\r\ncontent-length: {}\r\nconnection: close\r\n\r\n", body.len());
                let _ = stream.write_all(body);
            }
        });

        let mut context = tauri::test::mock_context(tauri::test::noop_assets());
        context.package_info_mut().version = "0.0.1".parse().unwrap();
        let config = serde_json::json!({ "pubkey": pubkey.trim(), "endpoints": [format!("{base}/latest.json")], "requireSignedVersion": true, "dangerousInsecureTransportProtocol": true });
        context.config_mut().plugins.0.insert("updater".into(), config);
        let app = tauri::test::mock_builder().plugin(tauri_plugin_updater::Builder::new().build()).build(context).unwrap();
        let updater = app.handle().updater_builder().executable_path(&installed).build().unwrap();
        tauri::async_runtime::block_on(async {
            let update = updater.check().await.unwrap().expect("the served version is newer");
            let bytes = update.download(|_, _| {}, || {}).await.unwrap();
            update.install(bytes).unwrap();
        });

        assert!(std::fs::read(&installed).unwrap() == appimage, "the installed file is not the release AppImage");
        assert_ne!(std::fs::metadata(&installed).unwrap().permissions().mode() & 0o111, 0, "the AppImage is no longer executable");
    }

    /// A Mac has a disk image and no installer, so a sentence that sends the person to the project
    /// page names what is there for them.
    #[test]
    fn a_mac_is_sent_to_the_disk_image_and_windows_to_the_installer() {
        for (os, there, not_there) in [(platform::Os::Windows, "installer", ".dmg"), (platform::Os::MacOs, ".dmg", "installer")] {
            for error in [Error::SignatureUtf8("x".into()), Error::UnsupportedArch, Error::ReleaseNotFound] {
                let said = plain(os, &error).say().message;
                assert!(said.contains(there) && !said.contains(not_there), "{os:?}: {said}");
            }
        }
    }

    #[test]
    fn a_page_that_is_not_json_says_it_may_need_a_sign_in() {
        assert!(failed(Error::ReleaseNotFound).message.contains("sign in first"));
    }

    #[test]
    fn a_system_without_updates_and_an_app_that_must_move_are_each_told_why() {
        assert_eq!(can_update(true, false), Ok(()));
        assert_eq!(can_update(false, false), Err(notice::UPDATE_UNSUPPORTED.say()));
        assert_eq!(can_update(true, true), Err(notice::UPDATE_MOVE_TO_APPLICATIONS.say()));
        let here = if cfg!(any(windows, target_os = "macos", target_os = "linux")) { Ok(()) } else { Err(notice::UPDATE_UNSUPPORTED.say()) };
        assert_eq!(ensure_supported(), here);
    }

    #[test]
    fn a_bad_signature_is_never_called_a_network_problem() {
        assert_eq!(plain(platform::Os::Windows, &Error::SignatureUtf8("x".into())).code, "shell.update.badSignature");
    }

    #[test]
    fn a_download_with_no_data_is_cut_off_and_data_keeps_it_alive() {
        tauri::async_runtime::block_on(async {
            let limit = Duration::from_millis(200);
            let last = Arc::new(Mutex::new(Instant::now()));
            let start = Instant::now();
            let touch = Arc::clone(&last);
            let feeder = tauri::async_runtime::spawn(async move {
                for _ in 0..4 {
                    tokio::time::sleep(Duration::from_millis(100)).await;
                    *touch.lock().unwrap() = Instant::now();
                }
            });
            stalled(&last, limit).await;
            feeder.await.unwrap();
            assert!(start.elapsed() >= Duration::from_millis(550), "{:?}", start.elapsed());
            assert!(start.elapsed() < Duration::from_secs(2), "{:?}", start.elapsed());
        });
    }
}
