# App icon sources

`icon.svg` is the app icon: a play mark over two subtitle bars, the lower bar in the translation colour, in midnight blue and gold. Every file in `app/src-tauri/icons` is made from the SVGs in this folder.

## Regenerate the icons

From the repository root, after `npm --prefix app install`:

```
node scripts/build_icons.mjs
```

`../palettes.json` lists the nine colors the person can choose in Settings. For each one the script runs `npx tauri icon` from `app` and replaces the 16, 24 and 32 px frames of the `.ico` with renders of the small SVGs:

- The default palette (`icon.svg`, midnight blue and gold) writes the app's own files in `app/src-tauri/icons`. It skips the Android and iOS folders.
- Every other palette writes `../palettes/<id>.ico` for Windows and `../palettes/<id>.png` for the Mac Dock.

The full-size art puts its bars on half pixels at the small sizes, so they blur. `icon-16.svg`, `icon-24.svg` and `icon-32.svg` are drawn on their own pixel grids, with no shadow and no gloss. The script paints them in the colors of each palette, which it reads from the palette's SVG. If you change `icon.svg`, change the three small SVGs to match.

`tauri icon` writes the chunks of `icon.icns` in a random order. A rerun can therefore change the bytes of `icon.icns` but not the images in it.

## Add or change a palette

1. Put the SVG in this folder, built like `icon.svg`: a `bg` gradient, a `<path>` play mark and an `amber` gradient.
2. Add its `id` and file name to `../palettes.json`, and the `id` to `PALETTES` in `app/src-tauri/src/appicon.rs`.
3. Add its name, `appicon.palette.<id>`, to the four catalogs in `app/src/i18n/catalog`.
4. Run the script.
