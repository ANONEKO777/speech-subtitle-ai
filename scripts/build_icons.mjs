// Regenerates app/src-tauri/icons from the SVGs in app/src-tauri/icons/source.
// Usage, from the repository root after `npm --prefix app install`: node scripts/build_icons.mjs
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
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

const work = mkdtempSync(join(tmpdir(), "vst-icons-"));
try {
  const full = join(work, "full");
  tauriIcon(join(source, "icon.svg"), full);
  for (const name of readdirSync(full)) {
    if (statSync(join(full, name)).isFile()) copyFileSync(join(full, name), join(icons, name));
  }

  const ico = readIco(readFileSync(join(full, "icon.ico")));
  for (const size of SMALL) {
    const out = join(work, `small-${size}`);
    tauriIcon(join(source, `icon-${size}.svg`), out, [size]);
    const entry = ico.find((e) => e.size === size);
    if (!entry) throw new Error(`tauri icon wrote no ${size} px frame into icon.ico`);
    entry.data = readFileSync(join(out, `${size}x${size}.png`));
  }
  writeFileSync(join(icons, "icon.ico"), writeIco(ico));
} finally {
  rmSync(work, { recursive: true, force: true });
}
