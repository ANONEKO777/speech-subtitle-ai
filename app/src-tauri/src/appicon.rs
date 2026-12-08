//! The colour of the app's icon, which the person picks in Settings. The choice is one word in a
//! file of the app data folder, so an update keeps it, and each start puts it back on the window or
//! the Dock and on the installer's shortcuts.

#[cfg(target_os = "macos")]
mod dock;
#[cfg(windows)]
mod windows;

use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use tauri::{AppHandle, Manager};

use crate::folders;
use crate::notice::{self, Said};

pub struct Palette {
    pub id: &'static str,
    /// The `.ico` on Windows, and a PNG everywhere else.
    art: &'static [u8],
}

macro_rules! palette {
    ($id:literal, $stem:literal) => {
        Palette {
            id: $id,
            #[cfg(windows)]
            art: include_bytes!(concat!("../icons/", $stem, ".ico")),
            #[cfg(not(windows))]
            art: include_bytes!(concat!("../icons/", $stem, ".png")),
        }
    };
}

/// The program file and the bundle carry this one, so showing it leaves the Dock and the shortcuts
/// as the installer made them.
const DEFAULT: Palette = palette!("midnight-gold", "icon");

/// The palettes of `icons/palettes.json`, in its order. A test keeps the two equal.
pub const PALETTES: [Palette; 9] = [
    palette!("blue-amber", "palettes/blue-amber"),
    DEFAULT,
    palette!("ink-green-gold", "palettes/ink-green-gold"),
    palette!("violet-pink", "palettes/violet-pink"),
    palette!("coral-gold", "palettes/coral-gold"),
    palette!("graphite-orange", "palettes/graphite-orange"),
    palette!("sky-yellow", "palettes/sky-yellow"),
    palette!("white-blue", "palettes/white-blue"),
    palette!("wine-champagne", "palettes/wine-champagne"),
];

const CHOICE_FILE: &str = "app-icon.txt";

fn find(id: &str) -> Option<&'static Palette> {
    PALETTES.iter().find(|p| p.id == id)
}

/// The choice on disk. A missing or unreadable file, and a name this version does not know, give the
/// default and are left as they are.
fn saved(user_data: &Path) -> &'static Palette {
    fs::read_to_string(user_data.join(CHOICE_FILE))
        .ok()
        .and_then(|text| find(text.trim()))
        .or_else(|| find(DEFAULT.id))
        .expect("the default is in the table")
}

fn save(user_data: &Path, palette: &Palette) -> io::Result<()> {
    fs::create_dir_all(user_data)?;
    folders::write_whole(&user_data.join(CHOICE_FILE), palette.id.as_bytes())
}

pub struct AppIcon {
    user_data: PathBuf,
    /// Held while a palette is saved and shown, so the start's restore cannot finish after a newer
    /// choice with an older one. The main thread never takes it: showing waits for the main thread.
    showing: Mutex<Shown>,
}

/// What showing an icon leaves behind: on Windows the handles the window now draws.
#[derive(Default)]
struct Shown {
    #[cfg(windows)]
    window: windows::WindowIcons,
}

impl AppIcon {
    pub fn new(user_data: PathBuf) -> Self {
        Self { user_data, showing: Mutex::default() }
    }
}

/// Puts the palette on the window or the Dock and on the shortcuts. Returns what could not be done.
fn show(app: &AppHandle, user_data: &Path, palette: &'static Palette, shown: &mut Shown) -> Vec<Said> {
    let changed = (palette.id != DEFAULT.id).then_some(palette);
    #[cfg(windows)]
    {
        windows::show(app, user_data, palette, changed.is_some(), &mut shown.window)
    }
    #[cfg(target_os = "macos")]
    {
        let _ = (user_data, shown);
        // `None` asks for the bundle's icon. A developer run has no bundle, so there it would put a
        // plain program's icon over the one Tauri set, and the default is drawn like any other.
        let art = (changed.is_some() || cfg!(dev)).then_some(palette.art);
        match app.run_on_main_thread(move || dock::set(art)) {
            Ok(()) => Vec::new(),
            Err(error) => vec![notice::ICON_NOT_SHOWN.with(&[("error", &error.to_string())])],
        }
    }
    #[cfg(not(any(windows, target_os = "macos")))]
    {
        let _ = (app, user_data, changed, shown, palette.art);
        Vec::new()
    }
}

/// Shows the saved choice again, off the main thread. Called at each start, once the app is running.
pub fn restore(app: AppHandle) {
    std::thread::spawn(move || {
        let state = app.state::<AppIcon>();
        let mut shown = state.showing.lock().unwrap();
        for problem in show(&app, &state.user_data, saved(&state.user_data), &mut shown) {
            eprintln!("{}", problem.message);
        }
    });
}

#[tauri::command]
pub fn app_icon(icon: tauri::State<'_, AppIcon>) -> &'static str {
    saved(&icon.user_data).id
}

/// Saves the choice and shows it. Rejects when it could not be saved. A saved choice that could not
/// be shown everywhere returns what was left out.
#[tauri::command]
pub async fn set_app_icon(app: AppHandle, id: String) -> Result<Vec<Said>, Said> {
    let palette = find(&id).ok_or_else(|| Said::plain(format!("{id:?} is not an icon colour")))?;
    let state = app.state::<AppIcon>();
    let mut shown = state.showing.lock().unwrap();
    save(&state.user_data, palette).map_err(|e| notice::ICON_NOT_SAVED.with(&[("error", &e.to_string())]))?;
    Ok(show(&app, &state.user_data, palette, &mut shown))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scratch(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("vst-appicon-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        dir
    }

    #[test]
    fn the_shell_has_the_palettes_of_the_table_the_window_reads() {
        let table: Vec<serde_json::Value> = serde_json::from_str(include_str!("../icons/palettes.json")).unwrap();
        let ids: Vec<_> = table.iter().map(|p| p["id"].as_str().unwrap()).collect();
        let defaults: Vec<_> = table.iter().filter(|p| p["default"] == true).map(|p| p["id"].as_str().unwrap()).collect();

        assert_eq!(PALETTES.map(|p| p.id).to_vec(), ids);
        assert_eq!(defaults, [DEFAULT.id]);
    }

    #[test]
    fn no_two_palettes_carry_the_same_art() {
        for (i, a) in PALETTES.iter().enumerate() {
            for b in &PALETTES[i + 1..] {
                assert_ne!(a.art, b.art, "{} and {}", a.id, b.id);
            }
        }
    }

    #[test]
    fn a_choice_outlives_the_process_that_made_it() {
        let data = scratch("kept");
        assert_eq!(saved(&data).id, "midnight-gold", "nothing chosen yet");

        save(&data, find("sky-yellow").unwrap()).unwrap();

        assert_eq!(saved(&data).id, "sky-yellow");
        fs::remove_dir_all(&data).unwrap();
    }

    #[test]
    fn a_name_this_version_does_not_know_shows_the_default_and_stays_on_disk() {
        let data = scratch("unknown");
        fs::create_dir_all(&data).unwrap();
        fs::write(data.join(CHOICE_FILE), "a-later-palette\n").unwrap();

        assert_eq!(saved(&data).id, "midnight-gold");

        assert_eq!(fs::read_to_string(data.join(CHOICE_FILE)).unwrap(), "a-later-palette\n");
        fs::remove_dir_all(&data).unwrap();
    }
}
