use objc2::{AllocAnyThread, MainThreadMarker};
use objc2_app_kit::{NSApplication, NSImage};
use objc2_foundation::NSData;

/// Draws `png` in the Dock while the app runs. `None` brings back the icon of the app bundle. Does
/// nothing off the main thread.
pub fn set(png: Option<&[u8]>) {
    let Some(main_thread) = MainThreadMarker::new() else {
        return;
    };
    let image = png.and_then(|bytes| NSImage::initWithData(NSImage::alloc(), &NSData::with_bytes(bytes)));
    // SAFETY: called on the main thread. AppKit declares the property `null_resettable`, so nil is allowed.
    unsafe { NSApplication::sharedApplication(main_thread).setApplicationIconImage(image.as_deref()) };
}
