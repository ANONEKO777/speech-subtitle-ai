//! The folders the app may write into and show: the ones the person picked in the native dialog,
//! plus the app's own screenshot and export folders. The list lives in a file under the app data
//! folder that only this process writes, so the backend can read it and the page cannot forge it.

use std::collections::HashSet;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::Mutex;

use crate::platform;

pub const LIST_FILE: &str = "output-folders.txt";
/// The network files and folders the person picked in a dialog or dropped on the window.
const NETWORK_FILE: &str = "network-picks.txt";
const APP_DIR: &str = "video-subtitle-translator";

pub fn user_data() -> PathBuf {
    if let Some(dir) = std::env::var_os("VST_USER_DATA").filter(|d| !d.is_empty()) {
        return PathBuf::from(dir);
    }
    platform::here::data_base().join(APP_DIR)
}

/// `VST_EXPORT_DIR`, the folder the drivers save exports into, since they cannot use the native
/// dialog. A build that carries its backend does not read it, so an installed app always asks.
#[cfg(not(ships_backend))]
pub fn export_override() -> Option<PathBuf> {
    std::env::var_os("VST_EXPORT_DIR").map(PathBuf::from)
}

#[cfg(ships_backend)]
pub fn export_override() -> Option<PathBuf> {
    None
}

/// Writes `bytes` to `path` in one step: beside it under a name of its own, flushed to the disk,
/// then renamed over it, so a cut leaves the old file or the new one.
pub fn write_whole(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    static NEXT: AtomicU32 = AtomicU32::new(0);
    let beside = format!(".vst-{}-{}.tmp", std::process::id(), NEXT.fetch_add(1, Ordering::Relaxed));
    let temporary = path.with_file_name(beside);
    let written = fs::File::create_new(&temporary)
        .and_then(|mut file| {
            file.write_all(bytes)?;
            file.sync_all()
        })
        .and_then(|()| fs::rename(&temporary, path));
    if written.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    written
}

fn real(path: &Path) -> Option<PathBuf> {
    path.canonicalize().ok()
}

/// A path as text that two spellings of one address share.
pub fn spelled(path: &Path) -> String {
    let text = path.to_string_lossy().replace('/', "\\").to_lowercase();
    let text = match text.strip_prefix(r"\\?\unc\") {
        Some(rest) => format!(r"\\{rest}"),
        None => text.strip_prefix(r"\\?\").map(str::to_owned).unwrap_or(text),
    };
    text.trim_end_matches('\\').to_owned()
}

/// Whether `asked` is one of `chosen`, or lies below one, judged by the spelling alone.
pub fn within(asked: &Path, chosen: &[PathBuf]) -> bool {
    let asked = spelled(asked);
    !asked.split('\\').any(|part| part == "..")
        && chosen.iter().map(|c| spelled(c)).any(|c| {
            !c.is_empty() && asked.strip_prefix(&c).is_some_and(|rest| rest.is_empty() || rest.starts_with('\\'))
        })
}

fn lines(list: &Path) -> Vec<PathBuf> {
    fs::read_to_string(list).unwrap_or_default().lines().filter(|l| !l.is_empty()).map(PathBuf::from).collect()
}

#[derive(Default)]
pub struct Folders {
    user_data: PathBuf,
    written: Mutex<HashSet<PathBuf>>,
}

impl Folders {
    pub fn new(user_data: PathBuf) -> Self {
        Self { user_data, written: Mutex::default() }
    }

    fn list(&self) -> PathBuf {
        self.user_data.join(LIST_FILE)
    }

    /// Remembers a folder the person picked, for the backend and for `allowed`.
    pub fn picked(&self, folder: &Path) -> Result<(), String> {
        if real(folder).is_none() {
            return Ok(());
        }
        self.remember(&self.list(), folder)
    }

    /// Remembers a file or folder the person pointed at, when it is on a network: `may_resolve`
    /// asks about no other network address. Anything on this PC needs no record.
    pub fn chose(&self, path: &Path) -> Result<(), String> {
        if !platform::here::is_network(path) {
            return Ok(());
        }
        self.remember(&self.user_data.join(NETWORK_FILE), path)
    }

    fn remember(&self, list: &Path, path: &Path) -> Result<(), String> {
        fs::create_dir_all(&self.user_data).map_err(|e| e.to_string())?;
        let mut lines = fs::read_to_string(list).unwrap_or_default();
        let line = path.to_string_lossy().into_owned();
        if lines.lines().any(|l| l == line) {
            return Ok(());
        }
        lines.push_str(&line);
        lines.push('\n');
        write_whole(list, lines.as_bytes()).map_err(|e| e.to_string())
    }

    /// Whether the file system may be asked about `path`, which a page script gave. A network
    /// address is asked about only when it is, or lies below, a place the person chose, a folder of
    /// the app's own, or a file this process wrote.
    pub fn may_resolve(&self, path: &Path) -> bool {
        if !platform::here::is_network(path) {
            return true;
        }
        let mut chosen = self.named_roots();
        chosen.extend(lines(&self.user_data.join(NETWORK_FILE)));
        chosen.extend(self.written.lock().unwrap().iter().cloned());
        // A dialog may give a mapped drive where the backend names the share behind it.
        within(path, &chosen) || within(path, &self.roots())
    }

    /// Remembers a file this process wrote.
    pub fn wrote(&self, file: &Path) {
        if let Some(file) = real(file) {
            self.written.lock().unwrap().insert(file);
        }
    }

    /// The folders the app may show, as they were named.
    fn named_roots(&self) -> Vec<PathBuf> {
        let mut roots = lines(&self.list());
        roots.push(self.user_data.join("screenshots"));
        roots.push(self.user_data.join("exports"));
        roots.extend(export_override());
        roots
    }

    fn roots(&self) -> Vec<PathBuf> {
        self.named_roots().iter().filter_map(|r| real(r)).collect()
    }

    /// The resolved path when `path` is a file this process wrote, or lies in a folder the app may
    /// show. Callers act on the returned path, so a link swapped in afterwards changes nothing.
    pub fn allowed(&self, path: &Path) -> Option<PathBuf> {
        if !self.may_resolve(path) {
            return None;
        }
        let path = real(path)?;
        let ok = self.written.lock().unwrap().contains(&path) || self.roots().iter().any(|r| path.starts_with(r));
        ok.then_some(path)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scratch(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("vst-folders-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn shows_only_the_app_folders_and_picked_ones() {
        let data = scratch("data");
        let picked = scratch("picked");
        let other = scratch("other");
        fs::create_dir_all(data.join("screenshots")).unwrap();
        fs::write(data.join("screenshots").join("a.png"), b"x").unwrap();
        fs::write(picked.join("b.png"), b"x").unwrap();
        fs::write(other.join("c.png"), b"x").unwrap();
        let folders = Folders::new(data.clone());

        assert!(folders.allowed(&data.join("screenshots")).is_some());
        assert!(folders.allowed(&data.join("screenshots").join("a.png")).is_some());
        assert!(folders.allowed(&picked.join("b.png")).is_none());
        folders.picked(&picked).unwrap();
        assert!(folders.allowed(&picked.join("b.png")).is_some());
        assert!(folders.allowed(&other.join("c.png")).is_none());
        assert!(folders.allowed(Path::new(r"C:\Windows\System32")).is_none());
        assert!(folders.allowed(&data.join("screenshots").join("..").join("..")).is_none());
        assert!(folders.allowed(&data.join("screenshots").join("missing.png")).is_none());
        folders.wrote(&other.join("c.png"));
        assert!(folders.allowed(&other.join("c.png")).is_some());
    }

    #[test]
    fn a_file_is_replaced_whole_and_never_written_into() {
        let dir = scratch("whole");
        let (file, other_name) = (dir.join("out.srt"), dir.join("same-file.srt"));
        fs::write(&file, b"old").unwrap();
        fs::hard_link(&file, &other_name).unwrap();

        write_whole(&file, b"new").unwrap();

        assert_eq!(fs::read(&file).unwrap(), b"new");
        assert_eq!(fs::read(&other_name).unwrap(), b"old", "the old content was not written over");
        fs::create_dir_all(dir.join("taken").join("inside")).unwrap();
        assert!(write_whole(&dir.join("taken"), b"x").is_err());
        let mut left: Vec<_> = fs::read_dir(&dir).unwrap().map(|e| e.unwrap().file_name()).collect();
        left.sort();
        assert_eq!(left, ["out.srt", "same-file.srt", "taken"], "no temporary file stays behind");
    }

    #[test]
    fn an_address_lies_within_a_chosen_place_by_its_spelling() {
        let chosen = [PathBuf::from(r"\\Server\Share\talks"), PathBuf::from(r"\\?\UNC\nas\media")];
        for inside in [r"\\server\share\talks", "//SERVER/share/talks/a.mp4", r"\\?\UNC\server\share\talks\a\b.mp4", r"\\nas\media\a.mp4"] {
            assert!(within(Path::new(inside), &chosen), "{inside}");
        }
        for outside in [r"\\server\share", r"\\server\share\talks2\a.mp4", r"\\server\share\talks\..\other.mp4", r"\\other\share\talks\a.mp4", r"\??\UNC\server\share\talks"] {
            assert!(!within(Path::new(outside), &chosen), "{outside}");
        }
        assert!(!within(Path::new(r"\\server\share"), &[PathBuf::new()]));
    }

    #[cfg(windows)]
    #[test]
    fn a_network_address_is_asked_about_only_after_the_person_chose_it() {
        let data = scratch("network");
        let folders = Folders::new(data.clone());
        let video = Path::new(r"\\vst-nowhere.invalid\share\talks\a.mp4");

        assert!(!folders.may_resolve(video));
        folders.chose(Path::new(r"\\vst-nowhere.invalid\share\talks")).unwrap();

        assert!(folders.may_resolve(video));
        assert!(Folders::new(data.clone()).may_resolve(video), "the choice survives a restart");
        assert!(!data.join(LIST_FILE).exists(), "the backend is given no folder to write into");
        assert!(folders.may_resolve(&data.join("anything")), "a path on this PC needs no choice");
    }

    #[test]
    fn the_list_survives_a_restart_and_has_no_duplicates() {
        let data = scratch("list");
        let picked = scratch("again");
        Folders::new(data.clone()).picked(&picked).unwrap();
        Folders::new(data.clone()).picked(&picked).unwrap();
        assert_eq!(fs::read_to_string(data.join(LIST_FILE)).unwrap().lines().count(), 1);
        assert!(Folders::new(data).allowed(&picked).is_some());
    }
}
