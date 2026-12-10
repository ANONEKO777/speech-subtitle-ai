// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";

const native = vi.hoisted(() => ({
  picked: null as { name: string; text: string } | null,
  saved: [] as { name: string; content: string }[],
}));
vi.mock("../api/backend", () => ({
  pickTextFile: () => Promise.resolve(native.picked),
  saveExport: (name: string, content: string) => {
    native.saved.push({ name, content });
    return Promise.resolve(`C:/out/${name}`);
  },
}));
import { TermsSection } from "./TermsSection";

const backend = { port: 1, token: "t" };

interface Entry {
  said: string[];
  wanted: Record<string, string>;
  note: string;
}
interface List {
  id: string;
  name: string;
  langs: string[];
  entries: Entry[];
}
let library: List[];
let sent: { method: string; path: string; body: unknown }[];
let refuse: { status: number; body: unknown } | null;

const LANGUAGES = {
  default: "zh-TW",
  languages: [
    { code: "zh-TW", name: "Traditional Chinese", native_name: "Traditional Chinese", quality: "stable" },
    { code: "ja", name: "Japanese", native_name: "Japanese", quality: "stable" },
    { code: "en", name: "English", native_name: "English", quality: "stable" },
  ],
  sources: [],
};

beforeEach(() => {
  native.picked = null;
  native.saved = [];
  sent = [];
  refuse = null;
  library = [{ id: "a", name: "Games", langs: ["zh-TW"], entries: [{ said: ["Dee Dee", "dede"], wanted: { "zh-TW": "DD king" }, note: "a king" }] }];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      const path = new URL(url).pathname;
      const body = typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : null;
      const reply = (value: unknown, status = 200) => Promise.resolve(new Response(typeof value === "string" ? value : JSON.stringify(value), { status }));
      if (method !== "GET") sent.push({ method, path, body });
      if (path === "/api/languages") return reply(LANGUAGES);
      if (refuse && method !== "GET") return reply(refuse.body, refuse.status);
      if (path === "/api/term-lists" && method === "GET") return reply({ lists: library });
      if (path === "/api/term-lists" && method === "POST") {
        const made = { id: `n${library.length}`, ...(body as Omit<List, "id">) };
        library.push(made);
        return reply(made, 201);
      }
      if (path === "/api/term-lists/import") {
        const made: List = { id: "imp", name: String(body?.["name"]), langs: ["ja"], entries: [{ said: ["x"], wanted: { ja: "y" }, note: "" }, { said: ["z"], wanted: {}, note: "" }] };
        library.push(made);
        return reply(made, 201);
      }
      const one = path.match(/^\/api\/term-lists\/([^/]+)(\/export)?$/);
      const found = library.find((l) => l.id === one?.[1]);
      if (one && found && one[2]) return reply(new URL(url).searchParams.get("format") === "json" ? '{"format":"yimu-term-list"}' : "said,zh-TW\r\n");
      if (one && found && method === "PUT") {
        Object.assign(found, body);
        return reply(found);
      }
      if (one && found && method === "DELETE") {
        library = library.filter((l) => l !== found);
        return reply({ deleted: found.id });
      }
      return reply({}, 404);
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const get = (id: string) => screen.getByTestId(id);
const input = (id: string) => get(id) as HTMLInputElement;
const type = (id: string, value: string) => fireEvent.change(get(id), { target: { value } });
const click = (id: string) => fireEvent.click(get(id));
const find = (id: string) => screen.findByTestId(id);

async function section(locale: "en" | "zh-TW" = "en") {
  render(
    <I18nProvider initial={locale}>
      <TermsSection backend={backend} />
    </I18nProvider>,
  );
  await find("terms-list-a");
}

describe("the lists", () => {
  it("shows each list with how many terms it has and the languages it has columns for", async () => {
    await section();
    expect(get("terms-list-a").textContent).toContain("Games");
    expect(get("terms-list-a").textContent).toContain("1 term");
    expect(get("terms-list-a").textContent).toContain("Traditional Chinese");
  });

  it("says there are none, in the window's language", async () => {
    library = [];
    render(
      <I18nProvider initial="zh-TW">
        <TermsSection backend={backend} />
      </I18nProvider>,
    );
    expect((await find("terms-empty")).textContent).toContain("還沒有專有名詞表");
  });
});

describe("making a list", () => {
  it("refuses a list with no name, and a row with no spelling, before anything is sent", async () => {
    await section();
    click("terms-new");
    click("terms-add-row");
    type("terms-note-0", "only a note");
    click("terms-save");
    const problems = (await find("terms-problems")).textContent ?? "";
    expect(problems).toContain("Give the list a name.");
    expect(problems).toContain("Row 1: write at least one spelling of the term.");
    expect(input("terms-said-0").getAttribute("aria-invalid")).toBe("true");
    expect(sent).toEqual([]);
  });

  it("refuses a name another list has", async () => {
    await section();
    click("terms-new");
    type("terms-name", " games ");
    click("terms-save");
    expect((await find("terms-problems")).textContent).toContain("Another list already has this name.");
  });

  it("saves the name, the columns and the rows, leaving out a blank row and an empty translation", async () => {
    await section();
    click("terms-new");
    type("terms-name", "Anime");
    fireEvent.change(get("terms-add-lang"), { target: { value: "ja" } });
    click("terms-add-row");
    type("terms-said-0", "Dee Dee | dede");
    type("terms-wanted-0-zh-TW", "DD king");
    click("terms-add-row");
    click("terms-add-row");
    type("terms-said-2", "Moo");
    type("terms-note-2", "a cow");
    click("terms-save");
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toEqual({
      method: "POST",
      path: "/api/term-lists",
      body: {
        name: "Anime",
        langs: ["zh-TW", "ja"],
        entries: [
          { said: ["Dee Dee", "dede"], wanted: { "zh-TW": "DD king" }, note: "" },
          { said: ["Moo"], wanted: {}, note: "a cow" },
        ],
      },
    });
    expect((await find("terms-status")).textContent).toBe('Saved "Anime".');
  });

  it("shows the reason when the backend refuses", async () => {
    await section();
    click("terms-new");
    type("terms-name", "Anime");
    refuse = { status: 422, body: { detail: "this term list can't be used: boom", notices: [{ code: "terms.invalid", message: "this term list can't be used: boom", params: { reason: "boom" } }] } };
    click("terms-save");
    expect((await find("terms-error")).textContent).toContain("boom");
  });
});

describe("editing a list", () => {
  it("renames it and changes a cell, and saves with PUT", async () => {
    await section();
    click("terms-list-a");
    expect(input("terms-name").value).toBe("Games");
    expect(input("terms-said-0").value).toBe("Dee Dee | dede");
    expect(get("terms-save").hasAttribute("disabled")).toBe(true);
    type("terms-name", "Games 2");
    type("terms-wanted-0-zh-TW", "DD lord");
    click("terms-save");
    await waitFor(() => expect(sent[0]?.method).toBe("PUT"));
    expect(sent[0]?.path).toBe("/api/term-lists/a");
    expect(sent[0]?.body).toMatchObject({ name: "Games 2", entries: [{ said: ["Dee Dee", "dede"], wanted: { "zh-TW": "DD lord" }, note: "a king" }] });
  });

  it("removes a row and a language column", async () => {
    await section();
    click("terms-list-a");
    click("terms-row-delete-0");
    expect(screen.queryByTestId("terms-row-0")).toBeNull();
    click("terms-remove-lang-zh-TW");
    expect(screen.queryByTestId("terms-col-zh-TW")).toBeNull();
  });

  it("asks before it drops changes that are not saved, and not when there are none", async () => {
    await section();
    click("terms-list-a");
    click("terms-back");
    await find("terms-new");
    click("terms-list-a");
    type("terms-name", "Changed");
    click("terms-back");
    expect(get("terms-discard-confirm")).toBeDefined();
    click("terms-discard-yes");
    await find("terms-new");
  });

  it("filters a long table and shows a page at a time", async () => {
    library[0]!.entries = Array.from({ length: 350 }, (_, i) => ({ said: [`term ${i}`], wanted: {}, note: i === 7 ? "needle" : "" }));
    await section();
    click("terms-list-a");
    expect(screen.getAllByTestId(/^terms-row-\d+$/)).toHaveLength(300);
    click("terms-more");
    expect(screen.getAllByTestId(/^terms-row-\d+$/)).toHaveLength(350);
    type("terms-filter", "needle");
    expect(screen.getAllByTestId(/^terms-row-\d+$/).map((r) => r.dataset["testid"] ?? r.getAttribute("data-testid"))).toEqual(["terms-row-7"]);
  });

  it("adds a row at the end and puts the cursor in it", async () => {
    await section();
    click("terms-list-a");
    click("terms-add-row");
    await waitFor(() => expect(document.activeElement).toBe(get("terms-said-1")));
  });
});

describe("deleting a list", () => {
  it("asks first, and deletes only when confirmed", async () => {
    await section();
    click("terms-list-a");
    click("terms-delete");
    expect(within(get("terms-delete-confirm")).getByText(/Games/)).toBeDefined();
    expect(sent).toEqual([]);
    click("terms-delete-yes");
    await find("terms-empty");
    expect(sent).toEqual([{ method: "DELETE", path: "/api/term-lists/a", body: null }]);
  });
});

describe("importing and exporting", () => {
  it("makes a list of the file picked, named after the file, and opens it", async () => {
    native.picked = { name: "my terms", text: "said,ja\nx,y" };
    await section();
    click("terms-import");
    await waitFor(() => expect(input("terms-name").value).toBe("my terms"));
    expect(sent[0]).toEqual({ method: "POST", path: "/api/term-lists/import", body: { text: "said,ja\nx,y", name: "my terms" } });
    expect(get("terms-status").textContent).toBe('Imported "my terms" with 2 terms.');
  });

  it("does nothing when the person cancels the dialog", async () => {
    await section();
    click("terms-import");
    await waitFor(() => expect(get("terms-import").hasAttribute("disabled")).toBe(false));
    expect(sent).toEqual([]);
  });

  it("saves the CSV and the JSON of a list through the save dialog, under the list's name", async () => {
    await section();
    click("terms-list-a");
    click("terms-export-csv");
    await waitFor(() => expect(native.saved).toHaveLength(1));
    click("terms-export-json");
    await waitFor(() => expect(native.saved).toHaveLength(2));
    expect(native.saved).toEqual([
      { name: "Games.csv", content: "said,zh-TW\r\n" },
      { name: "Games.json", content: '{"format":"yimu-term-list"}' },
    ]);
  });

  it("will not export changes that are not saved", async () => {
    await section();
    click("terms-list-a");
    type("terms-name", "Changed");
    expect(get("terms-export-csv").hasAttribute("disabled")).toBe(true);
  });
});
