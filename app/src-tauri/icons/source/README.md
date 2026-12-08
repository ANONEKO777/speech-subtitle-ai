# App icon sources

`icon.svg` is the app icon: a play mark over two subtitle bars, the lower bar in the translation colour, in midnight blue and gold. Every file in `app/src-tauri/icons` is made from the SVGs in this folder.

## Regenerate the icons

From the repository root, after `npm --prefix app install`:

```
node scripts/build_icons.mjs
```

The script runs `npx tauri icon icon.svg` from `app`, copies the desktop files into `app/src-tauri/icons`, and skips the Android and iOS folders. It then replaces the 16, 24 and 32 px frames of `icon.ico` with renders of `icon-16.svg`, `icon-24.svg` and `icon-32.svg`.

The full-size art puts its bars on half pixels at those sizes, so they blur. Each small SVG is drawn on its own pixel grid, with no shadow and no gloss, so the bars stay sharp. If you change `icon.svg`, change the three small SVGs to match.

`tauri icon` writes the chunks of `icon.icns` in a random order. A rerun can therefore change the bytes of `icon.icns` but not the images in it.

## Other palettes

The `palette-*.svg` files are the same design in the other eight palettes that were considered, kept for a possible later setting. Palette 2, midnight blue and gold, is `icon.svg`.

| File | Palette |
| --- | --- |
| `palette-1-blue-amber.svg` | Blue and amber |
| `palette-3-ink-green-gold.svg` | Ink green and gold |
| `palette-4-violet-pink.svg` | Violet and pink |
| `palette-5-coral-gold.svg` | Coral red and gold |
| `palette-6-graphite-orange.svg` | Graphite and orange |
| `palette-7-sky-yellow.svg` | Sky blue and yellow |
| `palette-8-white-blue.svg` | White and blue |
| `palette-9-wine-champagne.svg` | Wine red and champagne |

To build the icons from another palette, copy its file over `icon.svg`, change the colours in the three small SVGs, and run the script.
