/** A project keeps its own video language: the window never reads a code as English because it does not offer it, and never sends another one to a translated project. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { type ProjectView, fetchProject, startJob } from "./client";
import { detectLanguage, parseDetection } from "./detect";
import { planImport } from "./importPlan";
import { parseSourceCode } from "./sourceLang";
import { parseDefaultTargets, parseSourceTargets, targetFor } from "./targets";

const backend = { port: 1, token: "t" };
const target = (code: string) => ({ code, name: code, native_name: code, experimental: false });
const sources = [
  { code: "en", default_target: "zh-TW", targets: ["zh-TW", "ja", "ko"].map(target) },
  { code: "zh", default_target: "en", targets: ["ja", "en"].map(target) },
];
const known = { languages: [], targets: parseSourceTargets(sources), defaultTargets: parseDefaultTargets(sources) };
const reply = (over: object) => ({ id: "p", video_path: "D:/a.mp4", steps: { translate: { status: "done" } }, active_lang: "en", languages: { en: { translate: { status: "done" } } }, ...over });

const answer = (body: unknown, status = 200) => {
  const fetchImpl = vi.fn((_url: string, _init?: RequestInit) => Promise.resolve(new Response(JSON.stringify(body), { status })));
  vi.stubGlobal("fetch", fetchImpl);
  return fetchImpl;
};
const sentBody = (fetchImpl: ReturnType<typeof answer>) => fetchImpl.mock.calls[0]?.[1]?.body;
const chinese = async (): Promise<ProjectView> => {
  answer(reply({ source_lang: "zh", keep_script: false }));
  return fetchProject(backend, "p");
};

afterEach(() => vi.unstubAllGlobals());

describe("the video language a project holds", () => {
  it("is kept as written, and is English only when absent", () => {
    expect([parseSourceCode("zh"), parseSourceCode("xx"), parseSourceCode(undefined)]).toEqual(["zh", "xx", "en"]);
  });

  it("plays a translated Chinese project imported with English picked", async () => {
    const plan = planImport(await chinese(), { lang: "en", keepScript: false }, "zh-TW", known);
    expect(plan).toEqual({ kind: "play", prefer: "en" });
  });

  it("adds a language to a translated Chinese project as Chinese", async () => {
    const plan = planImport(await chinese(), { lang: "en", keepScript: false }, "ja", known);
    expect(plan).toEqual({ kind: "run", source: { lang: "zh", keepScript: false }, target: "ja", addsTarget: true });
  });

  it("sends a language this window cannot offer back unchanged", async () => {
    answer(reply({ source_lang: "xx" }));
    const project = await fetchProject(backend, "p");
    const fetchImpl = answer({ id: "j" });
    await startJob(backend, "p", project.source, "ja");
    expect(sentBody(fetchImpl)).toBe('{"source_lang":"xx","target_lang":"ja"}');
  });
});

describe("the job request", () => {
  it.each(["en", "ja", "ja+en"])("is what it was for %s", async (lang) => {
    const fetchImpl = answer({ id: "j" });
    await startJob(backend, "p", { lang, keepScript: false }, "ko");
    expect(sentBody(fetchImpl)).toBe(`{"source_lang":"${lang}","target_lang":"ko"}`);
  });

  it("says that the characters are kept only when they are", async () => {
    const fetchImpl = answer({ id: "j" });
    await startJob(backend, "p", { lang: "zh", keepScript: true }, "en");
    expect(sentBody(fetchImpl)).toBe('{"source_lang":"zh","keep_script":true,"target_lang":"en"}');
  });

  it("shows the reason of a refusal that carries one instead of saying a job is running", async () => {
    answer({ detail: "locked", notices: [{ code: "job.scriptLocked", params: {}, message: "locked" }] }, 409);
    await expect(startJob(backend, "p")).rejects.toMatchObject({ status: 409, message: "locked" });
  });
});

describe("the default subtitle language of a video language", () => {
  it("is the backend's when the wanted one is not offered, not the first listed", () => {
    expect(targetFor(known, "zh", "zh-TW")).toBe("en");
    expect(targetFor(known, "zh", "ja")).toBe("ja");
  });
});

describe("a guess in a language the window does not offer", () => {
  it("is no guess, not English", () => {
    const guess = parseDetection({ detected: "xx", suggested: "xx", confidence: 1, sure: true });
    expect([guess?.detected, guess?.suggested]).toEqual([null, null]);
  });
});

describe("the request for a guess", () => {
  it("says that this window offers Chinese", async () => {
    const fetchImpl = answer({ detected: "zh", suggested: "zh", confidence: 1, sure: true });
    const guess = await detectLanguage(backend, "D:/a.mp4", new AbortController().signal);
    expect(sentBody(fetchImpl)).toBe('{"video_path":"D:/a.mp4","offer_chinese":true}');
    expect(guess?.suggested).toBe("zh");
  });
});
