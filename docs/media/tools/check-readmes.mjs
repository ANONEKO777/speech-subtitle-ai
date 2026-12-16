// Checks the four READMEs and the four guides in docs/: within each set the same heading outline and
// the same images and links, every relative target exists, every anchor (in the page or in another
// Markdown page) matches a heading, a language switcher on top, and no long dashes.
// node docs/media/tools/check-readmes.mjs   (run from the repository root)
import { existsSync, readFileSync, statSync } from "node:fs";
import { basename, dirname, join } from "node:path";

const SETS = [
  ["README.md", "README.zh-TW.md", "README.zh-CN.md", "README.ja.md"],
  ["docs/GUIDE.md", "docs/GUIDE.zh-TW.md", "docs/GUIDE.zh-CN.md", "docs/GUIDE.ja.md"],
];
const failures = [];
const fail = (file, what) => failures.push(`${file}: ${what}`);

const slug = (title) =>
  title
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s-]/gu, "")
    .replace(/\s/g, "-");

const pages = new Map();
const parse = (file) => {
  if (!pages.has(file)) {
    const text = readFileSync(file, "utf8");
    const body = text.replace(/```[\s\S]*?```/g, "");
    const headings = [...body.matchAll(/^(#{1,6}) (.+)$/gm)].map((m) => ({ level: m[1].length, title: m[2] }));
    const targets = [...body.matchAll(/(?:\]\(|src=")([^)"\s]+)/g)].map((m) => m[1]);
    const seen = new Map();
    const slugs = new Set();
    for (const h of headings) {
      const s = slug(h.title);
      const n = seen.get(s) ?? 0;
      seen.set(s, n + 1);
      slugs.add(n ? `${s}-${n}` : s);
    }
    pages.set(file, { file, text, headings, targets, slugs });
  }
  return pages.get(file);
};

let count = 0;
for (const files of SETS) {
  const parsed = files.map(parse);
  const [first] = parsed;
  const siblings = new Set(files.map((f) => basename(f)));
  const isRelative = (t) => !/^(https?:|#)/.test(t) && !siblings.has(t);
  // A link to the page of the same language differs by design, so only its kind is compared.
  const shape = (t) => t.replace(/(README|GUIDE)(\.[\w-]+)?\.md/, "$1.md").replace(/#.*/, "");
  for (const doc of parsed) {
    count++;
    const outline = doc.headings.map((h) => h.level).join("");
    if (outline !== first.headings.map((h) => h.level).join("")) fail(doc.file, `heading outline ${outline} differs from ${first.file}`);

    const relative = doc.targets.filter(isRelative);
    if (JSON.stringify(relative.map(shape)) !== JSON.stringify(first.targets.filter(isRelative).map(shape))) {
      fail(doc.file, "relative links and images differ from " + first.file);
    }
    for (const target of relative) {
      const [path, anchor] = target.split("#");
      const resolved = join(dirname(doc.file), decodeURIComponent(path));
      if (!existsSync(resolved)) fail(doc.file, `missing target ${target}`);
      else if (statSync(resolved).size === 0) fail(doc.file, `empty target ${target}`);
      else if (anchor !== undefined && resolved.endsWith(".md") && !parse(resolved.replaceAll("\\", "/")).slugs.has(decodeURIComponent(anchor))) {
        fail(doc.file, `anchor ${target} matches no heading`);
      }
    }

    for (const target of doc.targets.filter((t) => t.startsWith("#"))) {
      if (!doc.slugs.has(decodeURIComponent(target.slice(1)))) fail(doc.file, `anchor ${target} matches no heading`);
    }

    const external = doc.targets.filter((t) => /^https?:/.test(t));
    const firstExternal = first.targets.filter((t) => /^https?:/.test(t));
    if (JSON.stringify(external) !== JSON.stringify(firstExternal)) fail(doc.file, "external links differ from " + first.file);

    const top = doc.text.split("\n").slice(0, 6).join("\n");
    for (const other of files) if (other !== doc.file && !top.includes(`](${basename(other)})`)) fail(doc.file, `no switcher link to ${other}`);
    if (/[—―–]/.test(doc.text)) fail(doc.file, "contains a long dash");
  }
}

console.log(failures.length ? failures.join("\n") : `ok: ${count} pages in ${SETS.length} sets`);
process.exit(failures.length ? 1 : 0);
