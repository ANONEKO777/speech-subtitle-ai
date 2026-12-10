//! Everything the shell does differently per operating system, as plain functions of an `Os` value,
//! so each branch is tested on whatever machine runs `cargo test`.

use std::ffi::OsString;
use std::path::{Path, PathBuf};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Os {
    Windows,
    MacOs,
    Linux,
    Other,
}

impl Os {
    pub const CURRENT: Os = if cfg!(windows) {
        Os::Windows
    } else if cfg!(target_os = "macos") {
        Os::MacOs
    } else if cfg!(target_os = "linux") {
        Os::Linux
    } else {
        Os::Other
    };
}

/// The packaged backend inside the resource folder: PyInstaller's `vst-backend` folder contents.
pub fn packaged_backend(os: Os) -> &'static str {
    if os == Os::Windows { "vst-backend.exe" } else { "vst-backend" }
}

/// The interpreter of the repository's `.venv`, relative to the repository root.
pub fn venv_python(os: Os) -> PathBuf {
    if os == Os::Windows {
        PathBuf::from(".venv").join("Scripts").join("python.exe")
    } else {
        PathBuf::from(".venv").join("bin").join("python")
    }
}

/// The person's home folder, as Python's `Path.home()` gives it: `$HOME`, an empty `$HOME` meaning
/// the root folder, and the account's own home folder when `$HOME` is not set at all. `account` is
/// asked only in that last case. A system with no home folder at all gets the root folder.
pub fn home_dir(home: Option<OsString>, account: impl FnOnce() -> Option<PathBuf>) -> PathBuf {
    match home {
        Some(home) if home.is_empty() => PathBuf::from("/"),
        Some(home) => PathBuf::from(home),
        None => account().unwrap_or_else(|| PathBuf::from("/")),
    }
}

/// The folder holding the app's data, below `APP_DIR`. It must equal `default_user_data` in
/// `backend/manager/storage.py`: a Mac keeps it in `~/Library/Application Support`, Windows in
/// `%LOCALAPPDATA%`, and anything else in `~/.local/share` as the backend does.
pub fn data_base(os: Os, local_app_data: Option<OsString>, home: PathBuf) -> PathBuf {
    let non_empty = |v: Option<OsString>| v.filter(|v| !v.is_empty()).map(PathBuf::from);
    match os {
        Os::Windows => non_empty(local_app_data).unwrap_or_default(),
        Os::MacOs => home.join("Library").join("Application Support"),
        Os::Linux | Os::Other => non_empty(local_app_data).unwrap_or_else(|| home.join(".local").join("share")),
    }
}

/// A program and its arguments, built for a test to read before anything starts.
#[derive(Debug, PartialEq, Eq)]
pub struct Launch {
    pub program: &'static str,
    pub args: Vec<OsString>,
}

/// Shows a file selected in the file manager, or opens a folder.
pub fn reveal(os: Os, path: &Path, is_file: bool) -> Launch {
    match (os, is_file) {
        (Os::Windows, true) => Launch { program: "explorer", args: vec![format!("/select,{}", path.display()).into()] },
        (Os::Windows, false) => Launch { program: "explorer", args: vec![path.into()] },
        (Os::MacOs, true) => Launch { program: "open", args: vec!["-R".into(), path.into()] },
        (Os::MacOs, false) => Launch { program: "open", args: vec![path.into()] },
        (Os::Linux | Os::Other, true) => Launch { program: "xdg-open", args: vec![path.parent().unwrap_or(path).into()] },
        (Os::Linux | Os::Other, false) => Launch { program: "xdg-open", args: vec![path.into()] },
    }
}

/// Opens an address in the default browser.
pub fn browse(os: Os, url: &str) -> Launch {
    let program = match os {
        Os::Windows => "explorer",
        Os::MacOs => "open",
        Os::Linux | Os::Other => "xdg-open",
    };
    Launch { program, args: vec![url.into()] }
}

impl Launch {
    pub fn spawn(self) -> Result<(), String> {
        std::process::Command::new(self.program).args(self.args).spawn().map(|_| ()).map_err(|e| e.to_string())
    }
}

/// Whether `path` is spelled as something other than a place on a drive of this PC: a share
/// (`\\server\share`, with either slash), or a device or NT name, which can reach one. Looking such
/// a path up makes Windows sign in to the server it names.
pub fn is_network(os: Os, path: &Path) -> bool {
    if os != Os::Windows {
        return false;
    }
    let text = path.to_string_lossy().replace('/', "\\");
    match text.strip_prefix(r"\\?\") {
        // `\\?\C:\...` is a long spelling of a drive path.
        Some(rest) => rest.as_bytes().get(1) != Some(&b':'),
        None => text.starts_with(r"\\") || text.starts_with(r"\??\"),
    }
}

/// A release has update artifacts and `latest.json` entries for Windows, the Mac app and the Linux
/// AppImage and `.deb`. Anywhere else the check says so instead of reporting a broken source.
pub fn updates_supported(os: Os) -> bool {
    os != Os::Other
}

/// Whether an update swaps the app's files under the running app, so the shell stops the backend
/// first and starts the app again itself: the Mac app, the Linux AppImage (replaced in place) and the
/// Linux `.deb` (installed with `dpkg`). The Windows installer ends and starts the app on its own.
pub fn replaces_itself(os: Os) -> bool {
    matches!(os, Os::MacOs | Os::Linux)
}

/// A copy of the Mac app that cannot be replaced where it runs: macOS runs a downloaded app that was
/// never moved from a random read-only path (App Translocation), and a disk image is read-only too.
pub fn must_move_to_applications(os: Os, exe: &Path, read_only: bool) -> bool {
    os == Os::MacOs && (read_only || exe.components().any(|part| part.as_os_str() == "AppTranslocation"))
}

/// Whether `path` is on a file system mounted read-only. A folder this account may merely not write
/// is not: the updater asks for an administrator there.
#[cfg(unix)]
pub fn on_read_only_volume(path: &Path) -> bool {
    use std::os::unix::ffi::OsStrExt;
    let Ok(path) = std::ffi::CString::new(path.as_os_str().as_bytes()) else {
        return false;
    };
    // SAFETY: a valid NUL-terminated string that outlives the call, which only reads it.
    let refused = unsafe { libc::access(path.as_ptr(), libc::W_OK) } != 0;
    refused && std::io::Error::last_os_error().raw_os_error() == Some(libc::EROFS)
}

#[cfg(not(unix))]
pub fn on_read_only_volume(_path: &Path) -> bool {
    false
}

/// The functions above for the system this binary runs on. Call sites use these, so `Os::CURRENT` is
/// named in one place and `here_follows_the_system_this_runs_on` covers every one of them.
pub mod here {
    use super::*;

    pub fn packaged_backend() -> &'static str {
        super::packaged_backend(Os::CURRENT)
    }

    pub fn venv_python() -> PathBuf {
        super::venv_python(Os::CURRENT)
    }

    pub fn data_base() -> PathBuf {
        let home = home_dir(std::env::var_os("HOME"), std::env::home_dir);
        super::data_base(Os::CURRENT, std::env::var_os("LOCALAPPDATA"), home)
    }

    pub fn reveal(path: &Path, is_file: bool) -> Launch {
        super::reveal(Os::CURRENT, path, is_file)
    }

    pub fn browse(url: &str) -> Launch {
        super::browse(Os::CURRENT, url)
    }

    pub fn updates_supported() -> bool {
        super::updates_supported(Os::CURRENT)
    }

    pub fn replaces_itself() -> bool {
        super::replaces_itself(Os::CURRENT)
    }

    pub fn must_move_to_applications() -> bool {
        std::env::current_exe()
            .is_ok_and(|exe| super::must_move_to_applications(Os::CURRENT, &exe, on_read_only_volume(&exe)))
    }

    pub fn is_network(path: &Path) -> bool {
        super::is_network(Os::CURRENT, path)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn os_str(s: &str) -> Option<OsString> {
        Some(OsString::from(s))
    }

    #[test]
    fn the_packaged_backend_has_an_exe_suffix_only_on_windows() {
        assert_eq!(packaged_backend(Os::Windows), "vst-backend.exe");
        assert_eq!(packaged_backend(Os::MacOs), "vst-backend");
        assert_eq!(packaged_backend(Os::Other), "vst-backend");
        assert_eq!(packaged_backend(Os::Linux), "vst-backend");
    }

    #[test]
    fn the_venv_interpreter_is_in_scripts_on_windows_and_bin_elsewhere() {
        assert_eq!(venv_python(Os::Windows), Path::new(".venv").join("Scripts").join("python.exe"));
        assert_eq!(venv_python(Os::MacOs), Path::new(".venv").join("bin").join("python"));
    }

    #[test]
    fn a_mac_keeps_its_data_where_the_backend_does() {
        let base = data_base(Os::MacOs, os_str(r"C:\ignored"), PathBuf::from("/Users/me"));
        assert_eq!(base, Path::new("/Users/me").join("Library").join("Application Support"));
    }

    #[test]
    fn windows_keeps_its_data_in_local_app_data_and_ignores_home() {
        assert_eq!(data_base(Os::Windows, os_str(r"C:\Users\me\AppData\Local"), PathBuf::from("/x")), Path::new(r"C:\Users\me\AppData\Local"));
    }

    #[test]
    fn a_missing_or_empty_base_gives_an_empty_one_as_before_on_windows() {
        assert_eq!(data_base(Os::Windows, None, PathBuf::from("/x")), PathBuf::new());
        assert_eq!(data_base(Os::Windows, os_str(""), PathBuf::new()), PathBuf::new());
    }

    #[test]
    fn linux_and_other_systems_follow_the_backend_default() {
        for os in [Os::Linux, Os::Other] {
            assert_eq!(data_base(os, os_str("/data"), PathBuf::from("/home/me")), Path::new("/data"));
            assert_eq!(data_base(os, None, PathBuf::from("/home/me")), Path::new("/home/me").join(".local").join("share"));
        }
    }

    #[test]
    fn a_share_or_a_device_name_is_told_from_a_drive_path() {
        for network in [r"\\server\share\a.mp4", "//server/share/a.mp4", r"\/server\share", r"\\?\UNC\server\share", r"\\?\GLOBALROOT\Device\Mup\server\share", r"\??\UNC\server\share", r"\\.\pipe\x"] {
            assert!(is_network(Os::Windows, Path::new(network)), "{network}");
            assert!(!is_network(Os::Other, Path::new(network)), "{network}");
        }
        for drive in [r"C:\talks\a.mp4", "C:/talks/a.mp4", r"\\?\C:\talks\a.mp4", r"\talks\a.mp4", r"talks\a.mp4"] {
            assert!(!is_network(Os::Windows, Path::new(drive)), "{drive}");
        }
    }

    #[test]
    fn explorer_selects_a_file_and_opens_a_folder() {
        let file = reveal(Os::Windows, Path::new(r"C:\a\b.png"), true);
        assert_eq!(file, Launch { program: "explorer", args: vec![OsString::from(r"/select,C:\a\b.png")] });
        let dir = reveal(Os::Windows, Path::new(r"C:\a"), false);
        assert_eq!(dir, Launch { program: "explorer", args: vec![OsString::from(r"C:\a")] });
    }

    #[test]
    fn a_mac_reveals_a_file_with_open_dash_r_and_opens_a_folder_plainly() {
        let file = reveal(Os::MacOs, Path::new("/Users/me/out.srt"), true);
        assert_eq!(file, Launch { program: "open", args: vec!["-R".into(), "/Users/me/out.srt".into()] });
        let dir = reveal(Os::MacOs, Path::new("/Users/me/out"), false);
        assert_eq!(dir, Launch { program: "open", args: vec!["/Users/me/out".into()] });
    }

    #[test]
    fn an_address_opens_with_the_launcher_of_each_system() {
        for (os, program) in [(Os::Windows, "explorer"), (Os::MacOs, "open"), (Os::Linux, "xdg-open"), (Os::Other, "xdg-open")] {
            assert_eq!(browse(os, "https://spdx.org/licenses/MIT.html"), Launch { program, args: vec!["https://spdx.org/licenses/MIT.html".into()] });
        }
    }

    #[test]
    fn windows_a_mac_and_linux_check_for_updates() {
        assert!(updates_supported(Os::Windows));
        assert!(updates_supported(Os::MacOs));
        assert!(updates_supported(Os::Linux));
        assert!(!updates_supported(Os::Other));
    }

    #[test]
    fn a_mac_app_and_a_linux_app_swap_themselves() {
        assert!(replaces_itself(Os::MacOs));
        assert!(replaces_itself(Os::Linux));
        assert!(!replaces_itself(Os::Windows));
        assert!(!replaces_itself(Os::Other));
    }

    #[test]
    fn a_translocated_or_read_only_mac_app_has_to_be_moved() {
        let translocated = Path::new("/private/var/folders/a/T/AppTranslocation/1F2E/d/Yimu.app/Contents/MacOS/video-subtitle-translator");
        let installed = Path::new("/Applications/Yimu.app/Contents/MacOS/video-subtitle-translator");
        let on_the_image = Path::new("/Volumes/Yimu/Yimu.app/Contents/MacOS/video-subtitle-translator");
        assert!(must_move_to_applications(Os::MacOs, translocated, false));
        assert!(must_move_to_applications(Os::MacOs, on_the_image, true));
        assert!(!must_move_to_applications(Os::MacOs, installed, false));
        assert!(!must_move_to_applications(Os::MacOs, on_the_image, false), "a volume that can be written");
        assert!(!must_move_to_applications(Os::Windows, translocated, true));
    }

    #[test]
    fn a_folder_that_can_be_written_is_not_a_read_only_volume() {
        assert!(!on_read_only_volume(&std::env::temp_dir()));
        assert!(!on_read_only_volume(Path::new("/no/such/folder")));
    }

    /// Since macOS 10.15 the system volume is mounted read-only.
    #[cfg(target_os = "macos")]
    #[test]
    fn the_sealed_system_volume_is_a_read_only_volume() {
        assert!(on_read_only_volume(Path::new("/System/Library")));
    }

    #[test]
    fn the_home_folder_is_what_python_finds() {
        let account = || Some(PathBuf::from("/home/passwd"));
        assert_eq!(home_dir(os_str("/Users/me"), account), Path::new("/Users/me"));
        assert_eq!(home_dir(os_str(""), account), Path::new("/"));
        assert_eq!(home_dir(None, account), Path::new("/home/passwd"));
        assert_eq!(home_dir(None, || None), Path::new("/"));
        assert_eq!(home_dir(os_str("/Users/me"), || panic!("the account is asked only without HOME")), Path::new("/Users/me"));
    }

    #[test]
    fn a_mac_with_no_home_variable_still_gets_an_absolute_data_folder() {
        let home = home_dir(None, || Some(PathBuf::from("/Users/me")));
        let base = data_base(Os::MacOs, None, home);
        assert_eq!(base, Path::new("/Users/me").join("Library").join("Application Support"));
        assert!(base.has_root());
        assert!(data_base(Os::MacOs, None, home_dir(Some(OsString::new()), || None)).has_root());
    }

    #[test]
    fn here_follows_the_system_this_runs_on() {
        let (os, launcher, exe, python, updates) = if cfg!(windows) {
            (Os::Windows, "explorer", "vst-backend.exe", Path::new(".venv").join("Scripts").join("python.exe"), true)
        } else if cfg!(target_os = "macos") {
            (Os::MacOs, "open", "vst-backend", Path::new(".venv").join("bin").join("python"), true)
        } else if cfg!(target_os = "linux") {
            (Os::Linux, "xdg-open", "vst-backend", Path::new(".venv").join("bin").join("python"), true)
        } else {
            (Os::Other, "xdg-open", "vst-backend", Path::new(".venv").join("bin").join("python"), false)
        };
        assert_eq!(Os::CURRENT, os);
        assert_eq!(here::browse("https://spdx.org/").program, launcher);
        assert_eq!(here::reveal(Path::new("/tmp"), false).program, launcher);
        assert_eq!(here::packaged_backend(), exe);
        assert_eq!(here::venv_python(), python);
        assert_eq!(here::updates_supported(), updates);
        assert_eq!(here::replaces_itself(), cfg!(any(target_os = "macos", target_os = "linux")));
        assert!(!here::must_move_to_applications(), "a test program is not translocated");
        let base = here::data_base();
        if cfg!(windows) {
            assert_eq!(base, PathBuf::from(std::env::var_os("LOCALAPPDATA").unwrap_or_default()));
        } else if cfg!(target_os = "macos") {
            assert!(base.ends_with(Path::new("Library").join("Application Support")), "{base:?}");
        } else {
            assert!(base.ends_with(Path::new(".local").join("share")) || std::env::var_os("LOCALAPPDATA").is_some(), "{base:?}");
        }
        assert_eq!(here::reveal(Path::new("/tmp/a.srt"), true), reveal(os, Path::new("/tmp/a.srt"), true));
    }
}
