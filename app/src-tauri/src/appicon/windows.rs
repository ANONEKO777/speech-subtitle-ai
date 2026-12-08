//! On Windows the window gets the icon itself, and the shortcuts to this program are pointed at an
//! `.ico` file in the app data folder. A pinned taskbar item and the program file are not touched.

use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::windows::ffi::{OsStrExt, OsStringExt};
use std::os::windows::fs::{FileTimesExt, MetadataExt};
use std::path::{Path, PathBuf};
use tauri::{AppHandle, Manager};
use windows::core::{Interface, PCWSTR};
use windows::Win32::Foundation::{E_ACCESSDENIED, HWND, LPARAM, WPARAM};
use windows::Win32::Storage::FileSystem::{SetFileAttributesW, FILE_FLAGS_AND_ATTRIBUTES};
use windows::Win32::System::Com::{
    CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize, IPersistFile, CLSCTX_INPROC_SERVER,
    COINIT_APARTMENTTHREADED, STGM_READ,
};
use windows::Win32::UI::HiDpi::{GetDpiForWindow, GetSystemMetricsForDpi};
use windows::Win32::UI::Shell::{
    FOLDERID_Desktop, FOLDERID_Programs, IShellLinkW, SHChangeNotify, SHGetKnownFolderPath, ShellLink,
    KF_FLAG_DEFAULT, SHCNE_UPDATEITEM, SHCNF_PATHW, SLGP_RAWPATH,
};
use windows::Win32::UI::WindowsAndMessaging::{
    DestroyIcon, LoadImageW, SendMessageW, HICON, ICON_BIG, ICON_SMALL, IMAGE_ICON, LR_LOADFROMFILE,
    SM_CXICON, SM_CXSMICON, WM_SETICON,
};

use super::Palette;
use crate::folders;
use crate::notice::{self, Said, Template};

/// Where the shortcuts' icon files go, below the app data folder.
const ICONS_DIR: &str = "app-icons";
/// How the name starts under which a shortcut is written, beside it, before it takes its place.
const PART: &str = ".vst-icon-";

pub fn show(app: &AppHandle, user_data: &Path, palette: &Palette, changed: bool, held: &mut WindowIcons) -> Vec<Said> {
    let not_shown = |error: String| notice::ICON_NOT_SHOWN.with(&[("error", &error)]);
    let icons = user_data.join(ICONS_DIR);
    let file = match icon_file(&icons, palette) {
        Ok(file) => file,
        Err(error) => return vec![not_shown(error.to_string())],
    };
    let mut problems = Vec::new();
    if let Some(window) = app.get_webview_window("main") {
        let set = window.hwnd().map_err(|e| e.to_string()).and_then(|hwnd| held.set(hwnd, &file));
        problems.extend(set.err().map(not_shown));
    }
    match std::env::current_exe() {
        Ok(exe) => {
            let dirs = shortcut_dirs(cfg!(ships_backend), std::env::var_os("VST_SHORTCUT_DIRS"), known_dirs);
            let wanted = changed.then_some(file.as_path());
            problems.extend(follow(&dirs, &exe, wanted, &icons).into_iter().map(|(_, problem)| problem));
        }
        Err(error) => problems.push(not_shown(error.to_string())),
    }
    problems
}

fn icon_file(icons: &Path, palette: &Palette) -> io::Result<PathBuf> {
    let file = icons.join(format!("{}.ico", palette.id));
    if !fs::read(&file).is_ok_and(|there| there == palette.art) {
        fs::create_dir_all(icons)?;
        folders::write_whole(&file, palette.art)?;
    }
    Ok(file)
}

/// The icons this process gave its window, which Windows draws from but does not own.
#[derive(Default)]
pub struct WindowIcons(Vec<isize>);

impl WindowIcons {
    /// Sets the title bar's icon and the taskbar button's from the frames of `file` that fit the
    /// window's scale.
    fn set(&mut self, window: HWND, file: &Path) -> Result<(), String> {
        let file = wide(file.as_os_str());
        // SAFETY: `window` is this process's window and `file` ends in a zero.
        let loaded = unsafe {
            let dpi = GetDpiForWindow(window);
            [(ICON_SMALL, SM_CXSMICON), (ICON_BIG, SM_CXICON)].map(|(kind, metric)| {
                let size = GetSystemMetricsForDpi(metric, dpi);
                LoadImageW(None, PCWSTR(file.as_ptr()), IMAGE_ICON, size, size, LR_LOADFROMFILE)
                    .map(|handle| (kind, handle.0 as isize))
                    .map_err(|e| e.message())
            })
        };
        if let Some(error) = loaded.iter().find_map(|l| l.as_ref().err()) {
            let error = error.clone();
            loaded.into_iter().flatten().for_each(|(_, handle)| destroy(handle));
            return Err(error);
        }
        let replaced = std::mem::take(&mut self.0);
        for (kind, handle) in loaded.into_iter().flatten() {
            // SAFETY: the handle is an icon loaded above, kept alive in `self` while the window draws it.
            unsafe { SendMessageW(window, WM_SETICON, Some(WPARAM(kind as usize)), Some(LPARAM(handle))) };
            self.0.push(handle);
        }
        replaced.into_iter().for_each(destroy);
        Ok(())
    }
}

fn destroy(icon: isize) {
    // SAFETY: only handles that `WindowIcons` loaded and no window draws any more come here.
    let _ = unsafe { DestroyIcon(HICON(icon as *mut _)) };
}

/// The folders whose shortcuts follow the choice. The installed app has the person's desktop and
/// Start menu, where the installer puts them. A developer build has only the folders named in
/// `VST_SHORTCUT_DIRS`, so a test run cannot reach a real shortcut.
fn shortcut_dirs(installed: bool, named: Option<OsString>, known: impl FnOnce() -> Vec<PathBuf>) -> Vec<PathBuf> {
    if installed {
        return known();
    }
    named.map(|list| std::env::split_paths(&list).filter(|d| !d.as_os_str().is_empty()).collect()).unwrap_or_default()
}

fn known_dirs() -> Vec<PathBuf> {
    [&FOLDERID_Desktop, &FOLDERID_Programs]
        .into_iter()
        .filter_map(|id| {
            // SAFETY: the returned text is read once and freed as the call documents.
            unsafe {
                let text = SHGetKnownFolderPath(id, KF_FLAG_DEFAULT, None).ok()?;
                let path = PathBuf::from(OsString::from_wide(text.as_wide()));
                CoTaskMemFree(Some(text.0 as *const _));
                Some(path)
            }
        })
        .collect()
}

/// The icon location to give a shortcut to this program, or None to leave it as it is. `wanted` is
/// the file of a palette other than the default. An icon the person set on the shortcut stays.
fn relocation(now: &Path, wanted: Option<&Path>, exe: &Path, icons: &Path) -> Option<PathBuf> {
    let ours = folders::within(now, &[icons.to_path_buf()]);
    let untouched = now.as_os_str().is_empty() || folders::spelled(now) == folders::spelled(exe);
    match wanted {
        Some(wanted) => (ours || untouched).then(|| wanted.to_path_buf()).filter(|w| folders::spelled(w) != folders::spelled(now)),
        None => ours.then(PathBuf::new),
    }
}

struct Com(bool);

impl Com {
    fn new() -> Self {
        // SAFETY: balanced by `drop` when it succeeded.
        Com(unsafe { CoInitializeEx(None, COINIT_APARTMENTTHREADED) }.is_ok())
    }
}

impl Drop for Com {
    fn drop(&mut self) {
        if self.0 {
            // SAFETY: this thread's successful `CoInitializeEx` above.
            unsafe { CoUninitialize() }
        }
    }
}

fn wide(text: &std::ffi::OsStr) -> Vec<u16> {
    text.encode_wide().chain([0]).collect()
}

fn from_wide(buffer: &[u16]) -> PathBuf {
    let end = buffer.iter().position(|&c| c == 0).unwrap_or(buffer.len());
    PathBuf::from(OsString::from_wide(&buffer[..end]))
}

/// Gives every shortcut directly in `dirs` that opens `exe` the icon `wanted`, or its own icon back.
/// A shortcut that opens something else, or is not one, is not written. Returns the ones that could
/// not be read or changed, and removes what a process that died while writing left in `dirs`.
fn follow(dirs: &[PathBuf], exe: &Path, wanted: Option<&Path>, icons: &Path) -> Vec<(PathBuf, Said)> {
    let _com = Com::new();
    // A shortcut keeps the long name of its target, and a program may be started under a short one.
    // Only this program's path is looked up: a shortcut's target is compared as it is written.
    let this = [exe.to_path_buf(), exe.canonicalize().unwrap_or_else(|_| exe.to_path_buf())];
    let mut left = Vec::new();
    let entries = dirs.iter().filter_map(|dir| fs::read_dir(dir).ok()).flatten();
    for path in entries.filter_map(|entry| Some(entry.ok()?.path())) {
        if path.file_name().is_some_and(|name| is_part(&name.to_string_lossy())) {
            let _ = fs::remove_file(&path);
        } else if path.extension().is_some_and(|e| e.eq_ignore_ascii_case("lnk")) && path.is_file() {
            if let Err((why, error)) = one(&path, &this, wanted, icons) {
                let problem = why.with(&[("path", &path.display().to_string()), ("error", &error)]);
                left.push((path, problem));
            }
        }
    }
    left
}

/// Whether `name` is one `replace` writes: the prefix, a process id, `.tmp`. Any other file in
/// these folders is the person's.
fn is_part(name: &str) -> bool {
    let id = name.strip_prefix(PART).and_then(|rest| rest.strip_suffix(".tmp"));
    id.is_some_and(|id| !id.is_empty() && id.bytes().all(|b| b.is_ascii_digit()))
}

fn one(shortcut: &Path, this: &[PathBuf], wanted: Option<&Path>, icons: &Path) -> Result<(), (&'static Template, String)> {
    // When another program holds the file, or a part of it, Windows can load it as an empty shortcut.
    fs::read(shortcut).map_err(|e| (&notice::ICON_SHORTCUT_UNREAD, e.to_string()))?;
    relocate(shortcut, this, wanted, icons).map_err(|e| (&notice::ICON_SHORTCUT, e.message()))
}

fn relocate(shortcut: &Path, this: &[PathBuf], wanted: Option<&Path>, icons: &Path) -> windows::core::Result<()> {
    let name = wide(shortcut.as_os_str());
    // SAFETY: COM calls on this thread, with buffers that outlive them. Nothing here calls
    // `Resolve`, so a shortcut's target is never searched for.
    unsafe {
        let link: IShellLinkW = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER)?;
        let file: IPersistFile = link.cast()?;
        let mut target = [0u16; 1024];
        let read = file
            .Load(PCWSTR(name.as_ptr()), STGM_READ)
            .and_then(|()| link.GetPath(&mut target, std::ptr::null_mut(), SLGP_RAWPATH.0 as u32));
        let target = from_wide(&target);
        if read.is_err() || !this.iter().any(|exe| folders::spelled(exe) == folders::spelled(&target)) {
            return Ok(());
        }
        let (mut location, mut index) = ([0u16; 1024], 0);
        link.GetIconLocation(&mut location, &mut index)?;
        let Some(next) = relocation(&from_wide(&location), wanted, &target, icons) else {
            return Ok(());
        };
        let next = wide(next.as_os_str());
        link.SetIconLocation(PCWSTR(next.as_ptr()), 0)?;
        replace(&file, shortcut)?;
        SHChangeNotify(SHCNE_UPDATEITEM, SHCNF_PATHW, Some(name.as_ptr() as *const _), None);
    }
    Ok(())
}

/// Saves `link` beside `shortcut` and renames that file over it, so a death or a failed write leaves
/// the old shortcut. `IPersistFile::Save` over the shortcut itself empties it first.
fn replace(link: &IPersistFile, shortcut: &Path) -> windows::core::Result<()> {
    let was = fs::symlink_metadata(shortcut)?;
    // The rename would put a plain file where a symbolic link was.
    if was.is_symlink() {
        return Err(E_ACCESSDENIED.into());
    }
    let part = shortcut.with_file_name(format!("{PART}{}.tmp", std::process::id()));
    let done = save_as(link, &part, &was).and_then(|()| Ok(fs::rename(&part, shortcut)?));
    if done.is_err() {
        let _ = fs::remove_file(&part);
    }
    done
}

/// Writes `link` to `part`, on the disk, with the attributes and the creation time of `was`.
fn save_as(link: &IPersistFile, part: &Path, was: &fs::Metadata) -> windows::core::Result<()> {
    let name = wide(part.as_os_str());
    // SAFETY: `name` ends in a zero and outlives the call. `false` leaves the link's own name alone.
    unsafe { link.Save(PCWSTR(name.as_ptr()), false) }?;
    let file = fs::OpenOptions::new().write(true).open(part)?;
    file.set_times(fs::FileTimes::new().set_created(was.created()?))?;
    file.sync_all()?;
    drop(file);
    // SAFETY: as above.
    unsafe { SetFileAttributesW(PCWSTR(name.as_ptr()), FILE_FLAGS_AND_ATTRIBUTES(was.file_attributes())) }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::windows::fs::OpenOptionsExt;
    use std::os::windows::io::AsRawHandle;
    use std::process::{Command, Stdio};
    use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
    use windows::Win32::Foundation::HANDLE;
    use windows::Win32::System::Com::STGM_READWRITE;
    use windows::Win32::Storage::FileSystem::{
        LockFileEx, FILE_ATTRIBUTE_ARCHIVE, FILE_ATTRIBUTE_HIDDEN, FILE_ATTRIBUTE_SYSTEM, FILE_SHARE_READ, FILE_SHARE_WRITE,
        LOCKFILE_EXCLUSIVE_LOCK,
    };
    use windows::Win32::System::IO::OVERLAPPED;
    use windows::Win32::System::Com::StructuredStorage::PROPVARIANT;
    use windows::Win32::Storage::EnhancedStorage::PKEY_AppUserModel_ID;
    use windows::Win32::UI::Shell::PropertiesSystem::IPropertyStore;

    /// A temporary folder that stands in for a desktop or a Start menu, removed afterwards.
    struct Place(PathBuf);

    impl Place {
        fn new(name: &str) -> Place {
            let dir = std::env::temp_dir().join(format!("vst-lnk-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            Place(dir)
        }

        /// A shortcut as the installer makes one: a target, an app id and no icon of its own.
        fn shortcut(&self, name: &str, target: &Path, icon: Option<&Path>) -> PathBuf {
            let path = self.0.join(name);
            let _com = Com::new();
            unsafe {
                let link: IShellLinkW = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER).unwrap();
                link.SetPath(PCWSTR(wide(target.as_os_str()).as_ptr())).unwrap();
                link.SetDescription(windows::core::w!("kept")).unwrap();
                if let Some(icon) = icon {
                    link.SetIconLocation(PCWSTR(wide(icon.as_os_str()).as_ptr()), 0).unwrap();
                }
                let store: IPropertyStore = link.cast().unwrap();
                store.SetValue(&PKEY_AppUserModel_ID, &PROPVARIANT::from("app.example")).unwrap();
                store.Commit().unwrap();
                let file: IPersistFile = link.cast().unwrap();
                file.Save(PCWSTR(wide(path.as_os_str()).as_ptr()), true).unwrap();
            }
            path
        }
    }

    impl Drop for Place {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[derive(Debug, PartialEq)]
    struct Read {
        target: PathBuf,
        icon: PathBuf,
        description: PathBuf,
        app_id: String,
    }

    fn read(shortcut: &Path) -> Read {
        let _com = Com::new();
        unsafe {
            let link: IShellLinkW = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER).unwrap();
            let file: IPersistFile = link.cast().unwrap();
            file.Load(PCWSTR(wide(shortcut.as_os_str()).as_ptr()), STGM_READ).unwrap();
            let (mut target, mut icon, mut description, mut index) = ([0u16; 1024], [0u16; 1024], [0u16; 1024], 0);
            link.GetPath(&mut target, std::ptr::null_mut(), SLGP_RAWPATH.0 as u32).unwrap();
            link.GetIconLocation(&mut icon, &mut index).unwrap();
            link.GetDescription(&mut description).unwrap();
            let store: IPropertyStore = link.cast().unwrap();
            let app_id = store.GetValue(&PKEY_AppUserModel_ID).unwrap().to_string();
            Read { target: from_wide(&target), icon: from_wide(&icon), description: from_wide(&description), app_id }
        }
    }

    /// A file that stands in for a program, since a shortcut stores what its target is.
    fn program(place: &Place, name: &str) -> PathBuf {
        let path = place.0.join(name);
        fs::write(&path, b"x").unwrap();
        path
    }

    #[test]
    fn our_shortcut_takes_the_colour_and_keeps_everything_else() {
        let (desktop, data) = (Place::new("ours-desktop"), Place::new("ours-data"));
        let exe = program(&data, "yimu.exe");
        let shortcut = desktop.shortcut("Yimu.lnk", &exe, None);
        let before = read(&shortcut);
        let wanted = data.0.join("icons").join("sky-yellow.ico");

        let failed = follow(std::slice::from_ref(&desktop.0), &exe, Some(&wanted), &data.0.join("icons"));

        assert_eq!(failed, []);
        assert_eq!(read(&shortcut), Read { icon: wanted, ..before });
    }

    #[test]
    fn a_program_started_under_another_spelling_still_owns_its_shortcut() {
        let (desktop, data) = (Place::new("spelled-desktop"), Place::new("spelled-data"));
        let exe = program(&data, "yimu.exe");
        fs::create_dir_all(data.0.join("sub")).unwrap();
        // As a short 8.3 name would, this names the same file in other letters than the shortcut keeps.
        let started_as = data.0.join("sub").join("..").join("yimu.exe");
        let shortcut = desktop.shortcut("Yimu.lnk", &exe, None);
        let wanted = data.0.join("icons").join("sky-yellow.ico");

        follow(std::slice::from_ref(&desktop.0), &started_as, Some(&wanted), &data.0.join("icons"));

        assert_eq!(read(&shortcut).icon, wanted);
    }

    #[test]
    fn the_default_gives_our_shortcut_its_own_icon_back() {
        let (desktop, data) = (Place::new("back-desktop"), Place::new("back-data"));
        let exe = program(&data, "yimu.exe");
        let icons = data.0.join("icons");
        let shortcut = desktop.shortcut("Yimu.lnk", &exe, Some(&icons.join("sky-yellow.ico")));

        follow(std::slice::from_ref(&desktop.0), &exe, None, &icons);

        assert_eq!(read(&shortcut).icon, PathBuf::new());
        assert_eq!(read(&shortcut).app_id, "app.example");
    }

    #[test]
    fn a_foreign_shortcut_a_chosen_icon_and_other_files_are_not_written() {
        let (desktop, data) = (Place::new("left-desktop"), Place::new("left-data"));
        let exe = program(&data, "yimu.exe");
        let other = program(&data, "other.exe");
        let mine = program(&data, "mine.ico");
        let icons = data.0.join("icons");
        let below = Place(desktop.0.join("below"));
        fs::create_dir_all(&below.0).unwrap();
        let broken = desktop.0.join("Broken.lnk");
        fs::write(&broken, b"not a shortcut").unwrap();
        let left = [
            desktop.shortcut("Other.lnk", &other, None),
            desktop.shortcut("Other with our icon.lnk", &other, Some(&icons.join("sky-yellow.ico"))),
            desktop.shortcut("Yimu, my icon.lnk", &exe, Some(&mine)),
            below.shortcut("Yimu in a folder below.lnk", &exe, None),
            broken,
        ];
        let before: Vec<_> = left.iter().map(|p| fs::read(p).unwrap()).collect();

        for wanted in [Some(icons.join("coral-gold.ico")), None] {
            let failed = follow(&[desktop.0.clone(), data.0.join("no such folder")], &exe, wanted.as_deref(), &icons);
            assert_eq!(failed, []);
            // After each step: a write that the next one undoes must not pass.
            assert_eq!(left.iter().map(|p| fs::read(p).unwrap()).collect::<Vec<_>>(), before);
        }
    }

    #[test]
    fn a_shortcut_that_cannot_be_written_is_named() {
        let (desktop, data) = (Place::new("locked-desktop"), Place::new("locked-data"));
        let exe = program(&data, "yimu.exe");
        let shortcut = desktop.shortcut("Yimu.lnk", &exe, None);
        let mut permissions = fs::metadata(&shortcut).unwrap().permissions();
        permissions.set_readonly(true);
        fs::set_permissions(&shortcut, permissions.clone()).unwrap();

        let failed = follow(std::slice::from_ref(&desktop.0), &exe, Some(&data.0.join("a.ico")), &data.0);

        assert_eq!(names(&desktop.0), ["Yimu.lnk"]);
        #[allow(clippy::permissions_set_readonly_false)]
        permissions.set_readonly(false);
        fs::set_permissions(&shortcut, permissions).unwrap();
        assert_eq!(failed.iter().map(|(path, _)| path).collect::<Vec<_>>(), [&shortcut]);
    }

    #[test]
    fn a_shortcut_that_another_program_holds_to_itself_is_named() {
        let (desktop, data) = (Place::new("held-desktop"), Place::new("held-data"));
        let exe = program(&data, "yimu.exe");
        let shortcut = desktop.shortcut("Yimu.lnk", &exe, None);
        let held = fs::OpenOptions::new().read(true).share_mode(0).open(&shortcut).unwrap();

        let failed = follow(std::slice::from_ref(&desktop.0), &exe, Some(&data.0.join("a.ico")), &data.0);

        drop(held);
        assert_eq!(failed.iter().map(|(path, _)| path).collect::<Vec<_>>(), [&shortcut]);
    }

    #[test]
    fn a_write_that_fails_part_way_leaves_the_old_shortcut() {
        let (desktop, data) = (Place::new("cut-desktop"), Place::new("cut-data"));
        let exe = program(&data, "yimu.exe");
        let shortcut = desktop.shortcut("Yimu.lnk", &exe, None);
        let padding = (3900 - fs::metadata(&shortcut).unwrap().len() as usize) / 2;
        unsafe {
            let _com = Com::new();
            let link: IShellLinkW = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER).unwrap();
            let file: IPersistFile = link.cast().unwrap();
            file.Load(PCWSTR(wide(shortcut.as_os_str()).as_ptr()), STGM_READWRITE).unwrap();
            link.SetArguments(PCWSTR(wide("a".repeat(padding).as_ref()).as_ptr())).unwrap();
            file.Save(PCWSTR(wide(shortcut.as_os_str()).as_ptr()), true).unwrap();
        }
        let before = fs::read(&shortcut).unwrap();
        assert!(before.len() < 4096, "{}", before.len());
        // Another program may read and write the file but has locked it from 4096 bytes on, so a
        // write that grows it in place stops there.
        let held = fs::OpenOptions::new().read(true).write(true).share_mode(FILE_SHARE_READ.0 | FILE_SHARE_WRITE.0).open(&shortcut).unwrap();
        let mut from = OVERLAPPED::default();
        from.Anonymous.Anonymous.Offset = 4096;
        unsafe {
            LockFileEx(HANDLE(held.as_raw_handle()), LOCKFILE_EXCLUSIVE_LOCK, None, 1 << 20, 0, &mut from).unwrap();
        }
        let long = data.0.join(format!("{}.ico", "a".repeat(120)));

        let failed = follow(std::slice::from_ref(&desktop.0), &exe, Some(&long), &data.0);

        drop(held);
        assert_eq!(failed.iter().map(|(path, _)| path).collect::<Vec<_>>(), [&shortcut]);
        assert_eq!(fs::read(&shortcut).unwrap(), before);
        assert_eq!(names(&desktop.0), ["Yimu.lnk"]);
    }

    fn names(dir: &Path) -> Vec<OsString> {
        let mut names: Vec<_> = fs::read_dir(dir).unwrap().map(|e| e.unwrap().file_name()).collect();
        names.sort();
        names
    }

    const WRITER: &str = "VST_TEST_SHORTCUT_WRITER";

    /// The test below runs this one in a process of its own, to kill it while it writes.
    #[test]
    fn writer_to_be_killed() {
        let Some(root) = std::env::var_os(WRITER).map(PathBuf::from) else { return };
        let (desktop, icons) = ([root.join("desk")], root.join("icons"));
        for wanted in [Some(icons.join("sky-yellow.ico")), None].iter().cycle() {
            follow(&desktop, &root.join("yimu.exe"), wanted.as_deref(), &icons);
        }
    }

    #[test]
    fn a_process_killed_while_it_writes_leaves_every_shortcut_whole() {
        let root = Place::new("killed");
        let desktop = Place(root.0.join("desk"));
        fs::create_dir_all(&desktop.0).unwrap();
        let exe = program(&root, "yimu.exe");
        let shortcuts: Vec<_> = (0..4).map(|i| desktop.shortcut(&format!("{i}.lnk"), &exe, None)).collect();
        let before = read(&shortcuts[0]);
        let icons = root.0.join("icons");
        let coloured = icons.join("sky-yellow.ico");
        let written = || shortcuts.iter().map(|p| fs::metadata(p).and_then(|m| m.modified()).ok()).collect::<Vec<_>>();

        for round in 0..100 {
            let untouched = written();
            let mut writer = Command::new(std::env::current_exe().unwrap())
                .args(["--exact", "appicon::windows::tests::writer_to_be_killed"])
                .env(WRITER, &root.0)
                .stdout(Stdio::null())
                .spawn()
                .unwrap();
            let started = Instant::now();
            while written() == untouched {
                assert!(started.elapsed() < Duration::from_secs(30), "the writer never wrote");
                std::thread::yield_now();
            }
            let somewhere = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().subsec_nanos() % 20_000;
            std::thread::sleep(Duration::from_micros(somewhere.into()));
            writer.kill().unwrap();
            writer.wait().unwrap();

            for shortcut in &shortcuts {
                let length = fs::metadata(shortcut).map(|m| m.len()).ok();
                assert!(length.is_some_and(|l| l > 0), "round {round}: {} has length {length:?}", shortcut.display());
                let now = read(shortcut);
                assert!(now.icon == PathBuf::new() || now.icon == coloured, "round {round}: {now:?}");
                assert_eq!(Read { icon: before.icon.clone(), ..now }, before, "round {round}");
            }
        }

        follow(std::slice::from_ref(&desktop.0), &exe, None, &icons);
        assert_eq!(names(&desktop.0), ["0.lnk", "1.lnk", "2.lnk", "3.lnk"]);
    }

    #[test]
    fn the_new_file_keeps_the_attributes_and_the_creation_time_of_the_old_one() {
        let (desktop, data) = (Place::new("kept-desktop"), Place::new("kept-data"));
        let exe = program(&data, "yimu.exe");
        let shortcut = desktop.shortcut("Yimu.lnk", &exe, None);
        let created = SystemTime::now() - Duration::from_secs(400 * 24 * 3600);
        let file = fs::OpenOptions::new().write(true).open(&shortcut).unwrap();
        file.set_times(fs::FileTimes::new().set_created(created)).unwrap();
        drop(file);
        let created = fs::metadata(&shortcut).unwrap().created().unwrap();
        let hidden = FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM | FILE_ATTRIBUTE_ARCHIVE;
        unsafe { SetFileAttributesW(PCWSTR(wide(shortcut.as_os_str()).as_ptr()), hidden).unwrap() };
        let wanted = data.0.join("icons").join("sky-yellow.ico");

        let failed = follow(std::slice::from_ref(&desktop.0), &exe, Some(&wanted), &data.0.join("icons"));

        assert_eq!(failed, []);
        assert_eq!(read(&shortcut).icon, wanted);
        let now = fs::metadata(&shortcut).unwrap();
        assert_eq!(now.file_attributes(), hidden.0);
        assert_eq!(now.created().unwrap(), created);
        assert_eq!(names(&desktop.0), ["Yimu.lnk"]);
    }

    #[test]
    fn what_a_dead_writer_left_is_removed_and_nothing_else() {
        let (desktop, data) = (Place::new("stray-desktop"), Place::new("stray-data"));
        let exe = program(&data, "yimu.exe");
        let theirs = [".vst-icon-.tmp", ".vst-icon-12 old.tmp", ".vst-icon-notes.tmp", ".vst-icon-notes.txt", "mine.tmp"];
        for name in theirs.iter().chain(&[".vst-icon-4242.tmp"]) {
            fs::write(desktop.0.join(name), b"x").unwrap();
        }

        let failed = follow(std::slice::from_ref(&desktop.0), &exe, None, &data.0);

        assert_eq!(failed, []);
        let mut kept = theirs.map(OsString::from);
        kept.sort();
        assert_eq!(names(&desktop.0), kept);
    }

    #[test]
    fn a_shortcut_stays_when_the_file_beside_it_cannot_be_written() {
        let (desktop, data) = (Place::new("full-desktop"), Place::new("full-data"));
        let exe = program(&data, "yimu.exe");
        let shortcut = desktop.shortcut("Yimu.lnk", &exe, None);
        let before = fs::read(&shortcut).unwrap();
        // A folder under the name the new file would take.
        fs::create_dir(desktop.0.join(format!(".vst-icon-{}.tmp", std::process::id()))).unwrap();

        let failed = follow(std::slice::from_ref(&desktop.0), &exe, Some(&data.0.join("a.ico")), &data.0);

        assert_eq!(failed.iter().map(|(path, _)| path).collect::<Vec<_>>(), [&shortcut]);
        assert_eq!(fs::read(&shortcut).unwrap(), before);
    }

    #[test]
    fn a_shortcut_that_is_a_symbolic_link_stays_one() {
        let (desktop, data) = (Place::new("symlink-desktop"), Place::new("symlink-data"));
        let exe = program(&data, "yimu.exe");
        let real = data.0.join("elsewhere.lnk");
        fs::copy(desktop.shortcut("made.lnk", &exe, None), &real).unwrap();
        fs::remove_file(desktop.0.join("made.lnk")).unwrap();
        let link = desktop.0.join("Yimu.lnk");
        // Windows lets only an administrator or developer mode make one. CI can, a desk often cannot.
        if std::os::windows::fs::symlink_file(&real, &link).is_err() {
            return;
        }

        let failed = follow(std::slice::from_ref(&desktop.0), &exe, Some(&data.0.join("a.ico")), &data.0);

        assert_eq!(failed.iter().map(|(path, _)| path).collect::<Vec<_>>(), [&link]);
        assert!(fs::symlink_metadata(&link).unwrap().is_symlink());
    }

    #[test]
    fn a_location_is_written_only_over_the_programs_own_or_ours() {
        let (exe, icons) = (Path::new(r"C:\App\yimu.exe"), Path::new(r"C:\Data\app-icons"));
        let sky = Path::new(r"C:\Data\app-icons\sky-yellow.ico");
        let coral = Path::new(r"C:\Data\app-icons\coral-gold.ico");
        let to = |now: &str, wanted: Option<&Path>| relocation(Path::new(now), wanted, exe, icons);

        assert_eq!(to("", Some(sky)), Some(sky.into()));
        assert_eq!(to(r"c:\app\YIMU.exe", Some(sky)), Some(sky.into()));
        assert_eq!(to(coral.to_str().unwrap(), Some(sky)), Some(sky.into()));
        assert_eq!(to(sky.to_str().unwrap(), Some(sky)), None, "already shown");
        assert_eq!(to(r"C:\Pictures\mine.ico", Some(sky)), None);
        assert_eq!(to(coral.to_str().unwrap(), None), Some(PathBuf::new()));
        assert_eq!(to("", None), None, "never changed");
        assert_eq!(to(r"C:\Pictures\mine.ico", None), None);
    }

    #[test]
    fn a_developer_build_reaches_only_the_folders_it_is_given() {
        let never = || -> Vec<PathBuf> { panic!("a developer build asked for the person's folders") };
        assert_eq!(shortcut_dirs(false, None, never), Vec::<PathBuf>::new());
        assert_eq!(shortcut_dirs(false, Some("".into()), never), Vec::<PathBuf>::new());
        assert_eq!(shortcut_dirs(false, Some(r"C:\t\desk;C:\t\menu".into()), never), [PathBuf::from(r"C:\t\desk"), PathBuf::from(r"C:\t\menu")]);

        let theirs = vec![PathBuf::from(r"C:\Users\x\Desktop")];
        assert_eq!(shortcut_dirs(true, Some(r"C:\t\desk".into()), || theirs.clone()), theirs, "the installed app ignores the variable");
    }

    #[test]
    fn the_installed_app_looks_on_the_desktop_and_in_the_start_menu() {
        let found = known_dirs();

        assert_eq!(found.len(), 2);
        assert!(found.iter().all(|d| d.is_dir()), "{found:?}");
        assert!(found[1].ends_with("Programs"), "{found:?}");
    }

    #[test]
    fn every_palette_file_has_the_sizes_windows_asks_for() {
        for palette in &super::super::PALETTES {
            let count = u16::from_le_bytes([palette.art[4], palette.art[5]]) as usize;
            let mut sizes: Vec<u32> = (0..count).map(|i| match palette.art[6 + 16 * i] { 0 => 256, n => u32::from(n) }).collect();
            sizes.sort_unstable();
            assert_eq!(sizes, [16, 24, 32, 48, 64, 256], "{}", palette.id);
        }
    }
}
