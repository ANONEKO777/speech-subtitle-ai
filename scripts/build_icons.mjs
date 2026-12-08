// Regenerates app/src-tauri/icons from the SVGs in app/src-tauri/icons/source: the app's own icon files
// from the default palette of icons/palettes.json, and icons/palettes/<id>.ico and .png for the others.
// Usage, from the repository root after `npm --prefix app install`: node scripts/build_icons.mjs
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const app = resolve(import.meta.dirname, "..", "app");
const icons = join(app, "src-tauri", "icons");
const source = join(icons, "source");
// The full-size art blurs its bars at these sizes, so the .ico takes them from SVGs drawn on that pixel grid.
const SMALL = [16, 24, 32];

function tauriIcon(svg, out, sizes) {
  const args = ["tauri", "icon", svg, "-o", out, ...(sizes ? ["-p", sizes.join(",")] : [])];
  execFileSync("npx", args, { cwd: app, stdio: "inherit", shell: process.platform === "win32" });
}

function readIco(buf) {
  const entries = [];
  for (let i = 0; i < buf.readUInt16LE(4); i++) {
    const at = 6 + 16 * i;
    const size = buf[at] || 256;
    entries.push({ size, data: buf.subarray(buf.readUInt32LE(at + 12), buf.readUInt32LE(at + 12) + buf.readUInt32LE(at + 8)) });
  }
  return entries;
}

function writeIco(entries) {
  const header = Buffer.alloc(6 + 16 * entries.length);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(entries.length, 4);
  let offset = header.length;
  entries.forEach(({ size, data }, i) => {
    const at = 6 + 16 * i;
    header[at] = size >= 256 ? 0 : size;
    header[at + 1] = size >= 256 ? 0 : size;
    header.writeUInt16LE(1, at + 4);
    header.writeUInt16LE(32, at + 6);
    header.writeUInt32LE(data.length, at + 8);
    header.writeUInt32LE(offset, at + 12);
    offset += data.length;
  });
  return Buffer.concat([header, ...entries.map((e) => e.data)]);
}

// What the small SVGs paint, read from a full-size SVG: they are drawn in the default palette's colours.
function colours(svg) {
  const pick = (pattern) => {
    const found = svg.match(pattern);
    if (!found) throw new Error(`no colour matches ${pattern}`);
    return found[1];
  };
  return {
    top: pick(/id="bg"[\s\S]*?offset="0" stop-color="(#\w+)"/),
    bottom: pick(/id="bg"[\s\S]*?offset="1" stop-color="(#\w+)"/),
    mark: pick(/<path [^>]*fill="(#\w+)"/),
    accent: pick(/id="amber"[\s\S]*?offset="0" stop-color="(#\w+)"/),
    border: svg.match(/fill="url\(#bg\)" stroke="(#\w+)"/)?.[1],
  };
}

function recolour(small, from, to) {
  const names = ["top", "bottom", "mark", "accent"];
  let out = small.replace(/#\w{6}/g, (colour) => {
    const name = names.find((n) => from[n] === colour);
    if (!name) throw new Error(`${colour} in a small SVG is not a colour of the default palette`);
    return to[name];
  });
  // A white icon has a hairline round it in the full art, or it is lost on a light taskbar.
  if (to.border) {
    out = out.replace(/<rect width="(\d+)" height="\d+" rx="([\d.]+)" fill="url\(#bg\)"\/>/, (_, size, rx) =>
      `<rect x=".5" y=".5" width="${size - 1}" height="${size - 1}" rx="${rx - 0.5}" fill="url(#bg)" stroke="${to.border}"/>`);
  }
  return out;
}

/** Renders one palette into a folder and returns its icon.ico with the small frames replaced. */
function render(art, small, work) {
  const full = join(work, "full");
  tauriIcon(art, full);
  const ico = readIco(readFileSync(join(full, "icon.ico")));
  for (const size of SMALL) {
    const out = join(work, `small-${size}`);
    const svg = join(work, `icon-${size}.svg`);
    writeFileSync(svg, small(size));
    tauriIcon(svg, out, [size]);
    const entry = ico.find((e) => e.size === size);
    if (!entry) throw new Error(`tauri icon wrote no ${size} px frame into icon.ico`);
    entry.data = readFileSync(join(out, `${size}x${size}.png`));
  }
  return { full, ico: writeIco(ico) };
}

const palettes = JSON.parse(readFileSync(join(icons, "palettes.json"), "utf8"));
const base = palettes.find((p) => p.default);
const baseColours = colours(readFileSync(join(source, base.art), "utf8"));
const smallBase = (size) => readFileSync(join(source, `icon-${size}.svg`), "utf8");
const others = join(icons, "palettes");

rmSync(others, { recursive: true, force: true });
mkdirSync(others);
for (const palette of palettes) {
  const art = join(source, palette.art);
  const to = colours(readFileSync(art, "utf8"));
  const work = mkdtempSync(join(tmpdir(), "vst-icons-"));
  try {
    const { full, ico } = render(art, palette.default ? smallBase : (size) => recolour(smallBase(size), baseColours, to), work);
    if (palette.default) {
      for (const name of readdirSync(full)) {
        if (statSync(join(full, name)).isFile()) copyFileSync(join(full, name), join(icons, name));
      }
      writeFileSync(join(icons, "icon.ico"), ico);
    } else {
      copyFileSync(join(full, "icon.png"), join(others, `${palette.id}.png`));
      writeFileSync(join(others, `${palette.id}.ico`), ico);
    }
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
}
