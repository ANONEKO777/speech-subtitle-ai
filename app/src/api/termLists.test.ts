import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./client";
import {
  NO_TERMS,
  createTermList,
  dismissFixReport,
  exportTermList,
  fetchConflicts,
  fetchFixReport,
  fetchProjectChoice,
  fetchTermLists,
  importTermList,
  parseChoice,
  parseConflicts,
  parseReport,
  parseTermLists,
  putProjectChoice,
  redoFixes,
  saveTermList,
  startTermFix,
  undoFixes,
} from "./termLists";

const backend = { port: 7, token: "tok" };

interface Sent {
  readonly method: string;
  readonly url: string;
  readonly body: unknown;
}
function serve(reply: unknown, status = 200) {
  const sent: Sent[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      sent.push({ method: init?.method ?? "GET", url: url.replace("http://127.0.0.1:7", ""), body: typeof init?.body === "string" ? JSON.parse(init.body) : null });
      return Promise.resolve(new Response(typeof reply === "string" ? reply : JSON.stringify(reply), { status }));
    }),
  );
  return sent;
}
afterEach(() => vi.unstubAllGlobals());

const LIST = { id: "a1", name: "Games", langs: ["zh-TW", "ja"], entries: [{ said: ["Dee Dee", "dede"], wanted: { "zh-TW": "DD", ja: "DD" }, note: "a king" }] };

describe("reading term lists", () => {
  it("reads each list with its columns and entries", () => {
    expect(parseTermLists({ lists: [LIST] })).toEqual([
      { id: "a1", name: "Games", langs: ["zh-TW", "ja"], entries: [{ said: ["Dee Dee", "dede"], wanted: { "zh-TW": "DD", ja: "DD" }, note: "a king" }] },
    ]);
  });

  it("refuses a reply that is not a list of lists, and an entry with no spelling", () => {
    expect(() => parseTermLists({})).toThrow(ApiError);
    expect(() => parseTermLists({ lists: [{ ...LIST, entries: [{ said: [], wanted: {}, note: "" }] }] })).toThrow(ApiError);
  });

  it("takes a missing note as empty and drops a translation that is not text", () => {
    const [list] = parseTermLists({ lists: [{ ...LIST, entries: [{ said: ["x"], wanted: { ja: 3, en: "y" } }] }] });
    expect(list?.entries[0]).toEqual({ said: ["x"], wanted: { en: "y" }, note: "" });
  });

  it("reads a choice, and a project with no file as none", () => {
    expect(parseChoice({ lists: ["a", "a", "b"], prefer: { dd: "b", bad: 4 } })).toEqual({ lists: ["a", "b"], prefer: { dd: "b" } });
    expect(parseChoice(null)).toEqual(NO_TERMS);
  });

  it("reads the conflicts and leaves out a malformed one", () => {
    expect(
      parseConflicts({
        conflicts: [
          { key: "dd", term: "Dee Dee", options: [{ list: "a", text: "X" }, { list: "b", text: "Y" }, { list: 1 }], chosen: "a" },
          { key: "no" },
        ],
      }),
    ).toEqual([{ key: "dd", term: "Dee Dee", options: [{ list: "a", text: "X" }, { list: "b", text: "Y" }], chosen: "a" }]);
  });
});

describe("the review of a correction", () => {
  const report = { lang: "zh-TW", made_at_ms: 5, looked: 4, unchecked: 1, fixes: [{ id: 3, before: "a", after: "b", terms: ["b"], state: "applied" }, { id: 4, before: "c", after: "d", terms: [], state: "weird" }, { id: 5, before: "e", after: "f", terms: ["f"], suggested: true, state: "suggested" }] };

  it("reads the counts and each fix, and skips a fix whose state is unknown", () => {
    expect(parseReport({ report })).toEqual({ lang: "zh-TW", madeAtMs: 5, looked: 4, unchecked: 1, auto: false, fixes: [
        { id: 3, before: "a", after: "b", terms: ["b"], suggested: false, state: "applied" },
        { id: 5, before: "e", after: "f", terms: ["f"], suggested: true, state: "suggested" },
      ],
    });
  });

  it("marks a report a translation made by itself", () => {
    expect(parseReport({ report: { ...report, auto: true } })?.auto).toBe(true);
  });

  it("says there is nothing to review when the reply has a null report, and refuses a reply without the field", () => {
    expect(parseReport({ report: null })).toBeNull();
    expect(() => parseReport({})).toThrow(ApiError);
  });
});

describe("what is sent", () => {
  it("creates a list with its name, columns and entries", async () => {
    const sent = serve(LIST);
    const made = await createTermList(backend, { name: "Games", langs: ["zh-TW"], entries: [{ said: ["x"], wanted: {}, note: "" }] });
    expect(made.id).toBe("a1");
    expect(sent).toEqual([{ method: "POST", url: "/api/term-lists", body: { name: "Games", langs: ["zh-TW"], entries: [{ said: ["x"], wanted: {}, note: "" }] } }]);
  });

  it("saves a list under its id and deletes nothing else", async () => {
    const sent = serve(LIST);
    await saveTermList(backend, "a/1", { name: "Games", langs: [], entries: [] });
    expect(sent[0]).toMatchObject({ method: "PUT", url: "/api/term-lists/a%2F1" });
  });

  it("imports the text of a file with the name to use", async () => {
    const sent = serve(LIST);
    await importTermList(backend, "said,zh-TW\nx,y", "terms");
    expect(sent[0]).toEqual({ method: "POST", url: "/api/term-lists/import", body: { text: "said,zh-TW\nx,y", name: "terms" } });
  });

  it("asks for the export in the format and reads it as text", async () => {
    const sent = serve("said,ja\r\n", 200);
    expect(await exportTermList(backend, "a1", "csv")).toBe("said,ja\r\n");
    expect(sent[0]?.url).toBe("/api/term-lists/a1/export?format=csv");
  });

  it("asks which terms differ with the choice and the language", async () => {
    const sent = serve({ conflicts: [] });
    await fetchConflicts(backend, { lists: ["a", "b"], prefer: { dd: "b" } }, "ja");
    expect(sent[0]).toEqual({ method: "POST", url: "/api/term-lists/conflicts", body: { term_lists: { lists: ["a", "b"], prefer: { dd: "b" } }, target_lang: "ja" } });
  });

  it("reads and writes the lists a project has on", async () => {
    const sent = serve({ lists: ["a"], prefer: {} });
    expect(await fetchProjectChoice(backend, "p1")).toEqual({ lists: ["a"], prefer: {} });
    await putProjectChoice(backend, "p1", { lists: ["a"], prefer: {} });
    expect(sent.map((s) => `${s.method} ${s.url}`)).toEqual(["GET /api/projects/p1/term-lists", "PUT /api/projects/p1/term-lists"]);
  });

  it("starts a correction of one language and returns its job", async () => {
    const sent = serve({ id: "job1", kind: "term_fix" }, 202);
    expect(await startTermFix(backend, "p1", "zh-TW")).toBe("job1");
    expect(sent[0]).toEqual({ method: "POST", url: "/api/projects/p1/term-fix", body: { target_lang: "zh-TW" } });
  });

  it("undoes, redoes and dismisses by language, and reads the report each gives", async () => {
    const sent = serve({ report: null });
    await fetchFixReport(backend, "p1", "zh-TW");
    await undoFixes(backend, "p1", "zh-TW", [3, 4]);
    await redoFixes(backend, "p1", "zh-TW", [3]);
    await dismissFixReport(backend, "p1", "zh-TW");
    expect(sent.map((s) => `${s.method} ${s.url}`)).toEqual([
      "GET /api/projects/p1/term-fix?target_lang=zh-TW",
      "POST /api/projects/p1/term-fix/undo?target_lang=zh-TW",
      "POST /api/projects/p1/term-fix/redo?target_lang=zh-TW",
      "DELETE /api/projects/p1/term-fix?target_lang=zh-TW",
    ]);
    expect(sent[1]?.body).toEqual({ ids: [3, 4] });
  });

  it("keeps the notices of a refusal so the window can word them", async () => {
    serve({ detail: "no term list is on", notices: [{ code: "terms.noneOn", message: "no term list is on", params: {} }] }, 409);
    const error = await startTermFix(backend, "p1", "zh-TW").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).notices.map((n) => n.code)).toEqual(["terms.noneOn"]);
  });

  it("reads the library from the reply of the list route", async () => {
    serve({ lists: [LIST] });
    expect((await fetchTermLists(backend))[0]?.name).toBe("Games");
  });
});
