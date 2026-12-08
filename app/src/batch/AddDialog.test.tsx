// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import type { UiLanguage } from "../i18n/locale";
import { AddDialog, pathKey, rowsFor } from "./AddDialog";

const target = (code: string, nativeName: string, experimental = false) => ({ code, name: code, nativeName, experimental });
const languages = {
  defaultCode: "zh-TW",
  languages: [
    { code: "zh-TW", name: "Traditional Chinese", nativeName: "繁體中文（台灣）", quality: "stable" as const },
    { code: "zh-CN", name: "Simplified Chinese", nativeName: "简体中文", quality: "stable" as const },
    { code: "en", name: "English", nativeName: "English", quality: "stable" as const },
    { code: "ko", name: "Korean", nativeName: "한국어", quality: "experimental" as const },
  ],
  unavailable: {},
  targets: {
    en: [target("zh-TW", "繁體中文（台灣）"), target("zh-CN", "简体中文"), target("ko", "한국어", true)],
    ja: [target("zh-TW", "繁體中文（台灣）"), target("zh-CN", "简体中文"), target("en", "English"), target("ko", "한국어", true)],
    "ja+en": [target("zh-TW", "繁體中文（台灣）")],
  },
};
const codesOf = (testid: string, at = 0) => (screen.getAllByTestId(testid)[at] as HTMLElement).dataset["codes"];
const open = (testid: string, at = 0) => fireEvent.click(screen.getAllByTestId(testid)[at] as HTMLElement);
const backend = { port: 1, token: "t" };

/** Answers the language guess with a refusal, which leaves every picker as it was, and the queue with success. */
function stubFetch(detected?: unknown) {
  const fetchImpl = vi.fn((url: string) =>
    Promise.resolve(
      url.includes("/api/languages/detect")
        ? detected === undefined
          ? new Response("{}", { status: 503 })
          : new Response(JSON.stringify(detected), { status: 200 })
        : new Response(JSON.stringify({ added: [], skipped: [] }), { status: 201 }),
    ),
  );
  vi.stubGlobal("fetch", fetchImpl);
  return fetchImpl;
}

const queued = (fetchImpl: ReturnType<typeof stubFetch>) => {
  const call = fetchImpl.mock.calls.find(([url]) => url.includes("/api/queue/items")) as unknown as [string, RequestInit];
  return JSON.parse(String(call[1].body)).items;
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the add dialog and the video language", () => {
  it("a Japanese row offers the targets the backend lists for it, and the body carries source_lang", async () => {
    const fetchImpl = stubFetch();
    render(
      <AddDialog
        backend={backend}
        languages={languages}
        initial={[...rowsFor(["D:/a.mp4"], ["ko"], "en"), ...rowsFor(["D:/b.mp4"], ["zh-TW"], "en")]}
        onClose={() => undefined}
        onAdded={() => undefined}
      />,
    );
    const [first] = screen.getAllByTestId("add-row-source");
    fireEvent.change(first as HTMLElement, { target: { value: "ja" } });
    expect(codesOf("add-row-lang", 0)).toBe("ko");
    expect(codesOf("add-row-lang", 1)).toBe("zh-TW");
    open("add-row-lang", 0);
    const offered = [...document.querySelectorAll('input[data-testid^="add-row-lang-"]')].map((e) => e.getAttribute("data-testid"));
    expect(offered).toEqual(["add-row-lang-zh-TW", "add-row-lang-zh-CN", "add-row-lang-en", "add-row-lang-ko"]);
    expect(screen.getByTestId("add-source-note").textContent).toContain("只會重新翻譯");
    fireEvent.click(screen.getByTestId("add-submit"));
    await waitFor(() => expect(fetchImpl.mock.calls.some(([url]) => url.includes("/api/queue/items"))).toBe(true));
    expect(queued(fetchImpl)).toEqual([
      { path: "D:/a.mp4", target_lang: "ko", source_lang: "ja" },
      { path: "D:/b.mp4", target_lang: "zh-TW", source_lang: "en" },
    ]);
  });

  it("a row can pick several targets: one request item lists them in the backend's order, and the experimental one is labelled", async () => {
    const fetchImpl = stubFetch();
    render(
      <AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.mp4"], ["zh-TW"], "ja")} onClose={() => undefined} onAdded={() => undefined} />,
    );
    open("add-row-lang");
    fireEvent.click(screen.getByTestId("add-row-lang-ko"));
    fireEvent.click(screen.getByTestId("add-row-lang-en"));
    expect(codesOf("add-row-lang")).toBe("zh-TW,en,ko");
    expect(screen.getByTestId("add-row-lang-list").textContent).toContain("實驗性");
    expect(screen.getByTestId("add-source-note").textContent).toContain("實驗性：");
    fireEvent.click(screen.getByTestId("add-submit"));
    await waitFor(() => expect(fetchImpl.mock.calls.some(([url]) => url.includes("/api/queue/items"))).toBe(true));
    expect(queued(fetchImpl)).toEqual([{ path: "D:/a.mp4", target_langs: ["zh-TW", "en", "ko"], source_lang: "ja" }]);
  });

  it("the last language of a row cannot be unchecked", () => {
    render(
      <AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.mp4"], ["zh-TW"], "ja")} onClose={() => undefined} onAdded={() => undefined} />,
    );
    open("add-row-lang");
    const only = screen.getByTestId("add-row-lang-zh-TW") as HTMLInputElement;
    expect(only.disabled).toBe(true);
    fireEvent.click(screen.getByTestId("add-row-lang-en"));
    expect((screen.getByTestId("add-row-lang-zh-TW") as HTMLInputElement).disabled).toBe(false);
  });

  it("changing a row to English speech takes English away from its targets, and keeps the rest", () => {
    render(
      <AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.mp4"], ["zh-TW"], "ja")} onClose={() => undefined} onAdded={() => undefined} />,
    );
    open("add-row-lang");
    fireEvent.click(screen.getByTestId("add-row-lang-en"));
    fireEvent.click(screen.getByTestId("add-row-lang-ko"));
    fireEvent.change(screen.getByTestId("add-row-source"), { target: { value: "en" } });
    expect(codesOf("add-row-lang")).toBe("zh-TW,ko");
  });

  it("a mixed row has Traditional Chinese only, shows the 24 GB note and sends ja+en", async () => {
    const fetchImpl = stubFetch();
    render(
      <AddDialog
        backend={backend}
        languages={languages}
        initial={rowsFor(["D:/a.mp4"], ["ko"], "en")}
        onClose={() => undefined}
        onAdded={() => undefined}
      />,
    );
    fireEvent.change(screen.getByTestId("add-row-source"), { target: { value: "ja+en" } });
    expect(codesOf("add-row-lang")).toBe("zh-TW");
    expect((screen.getByTestId("add-row-lang") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("add-source-note").textContent).toContain("24 GB");
    fireEvent.click(screen.getByTestId("add-submit"));
    await waitFor(() => expect(fetchImpl.mock.calls.some(([url]) => url.includes("/api/queue/items"))).toBe(true));
    expect(queued(fetchImpl)).toEqual([{ path: "D:/a.mp4", target_lang: "zh-TW", source_lang: "ja+en" }]);
  });

  it("shows the mixed choice disabled with its reason when this machine cannot run it", () => {
    render(
      <AddDialog
        backend={backend}
        languages={{ ...languages, unavailable: { "ja+en": "這台電腦沒有安裝混合語言所需的模型" } }}
        initial={[]}
        onClose={() => undefined}
        onAdded={() => undefined}
      />,
    );
    const options = [...(screen.getByTestId("add-default-source") as HTMLSelectElement).options];
    const mixed = options.find((o) => o.value === "ja+en");
    expect(mixed?.disabled).toBe(true);
    expect(mixed?.textContent).toContain("這台電腦沒有安裝混合語言所需的模型");
  });

  describe("the guess about each video", () => {
    const guess = (code: string, extra: object = {}) => ({
      detected: code,
      suggested: code,
      mixed_unavailable: null,
      confidence: 1,
      sure: true,
      shares: { ja: code === "ja" ? 1 : 0, en: code === "en" ? 1 : 0 },
      ...extra,
    });
    const open = (paths: string[]) =>
      render(
        <AddDialog backend={backend} languages={languages} initial={rowsFor(paths, ["zh-TW"], null)} onClose={() => undefined} onAdded={() => undefined} />,
      );
    const submit = () => screen.getByTestId("add-submit") as HTMLButtonElement;
    const rowSource = () => (screen.getByTestId("add-row-source") as HTMLSelectElement).value;

    it("preselects the language heard and says so on the row", async () => {
      const fetchImpl = stubFetch(guess("ja"));
      open(["D:/a.mp4"]);
      await waitFor(() => expect(rowSource()).toBe("ja"));
      expect(screen.getByTestId("add-row-detect").textContent).toBe("偵測到：日文（信心 100%）");
      expect(screen.queryByTestId("add-row-hint")).toBeNull();
      fireEvent.click(screen.getByTestId("add-submit"));
      await waitFor(() => expect(fetchImpl.mock.calls.some(([url]) => url.includes("/api/queue/items"))).toBe(true));
      expect(queued(fetchImpl)).toEqual([{ path: "D:/a.mp4", target_lang: "zh-TW", source_lang: "ja" }]);
    });

    it("asks about one video at a time", async () => {
      let running = 0;
      let most = 0;
      vi.stubGlobal(
        "fetch",
        vi.fn(async () => {
          most = Math.max(most, ++running);
          await new Promise((r) => setTimeout(r, 10));
          running--;
          return new Response(JSON.stringify(guess("en")), { status: 200 });
        }),
      );
      open(["D:/a.mp4", "D:/b.mp4", "D:/c.mp4"]);
      await waitFor(() => {
        const notes = screen.getAllByTestId("add-row-detect");
        expect(notes).toHaveLength(3);
        expect(notes.every((n) => n.getAttribute("data-state") === "done")).toBe(true);
      });
      expect(most).toBe(1);
    });

    it("never replaces a language the person chose, and offers the switch instead", async () => {
      let answer: (r: Response) => void = () => undefined;
      vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => (answer = resolve))));
      open(["D:/a.mp4"]);
      fireEvent.change(screen.getByTestId("add-row-source"), { target: { value: "en" } });
      answer(new Response(JSON.stringify(guess("ja")), { status: 200 }));
      await waitFor(() => expect(screen.getByTestId("add-row-hint").textContent).toContain("這部影片聽起來是日文，目前選的是英文"));
      expect(rowSource()).toBe("en");
      fireEvent.click(screen.getByTestId("add-row-switch"));
      expect(rowSource()).toBe("ja");
      expect(screen.queryByTestId("add-row-hint")).toBeNull();
    });

    it.each([
      ["the guess fails", undefined, "無法自動偵測這部影片的語言，請選擇影片語言"],
      ["the guess is not clear", guess("ja", { sure: false, confidence: 0.75 }), "可能是日文（信心 75%），請確認影片語言"],
      ["no speech is heard", guess("ja", { detected: null, suggested: null, sure: false }), "聽不出影片裡說的是什麼語言，請選擇影片語言"],
    ])("takes no language and asks for one when %s", async (_when, detected, said) => {
      const fetchImpl = stubFetch(detected);
      open(["D:/a.mp4"]);
      await waitFor(() => expect(screen.getByTestId("add-row-detect").textContent).toBe(said));
      expect(rowSource()).toBe("");
      expect(submit().disabled).toBe(true);
      expect(screen.getByTestId("add-language-status").textContent).toBe("請先為標示的項目選擇影片語言");
      expect(screen.getByTestId("add-row-source").getAttribute("aria-invalid")).toBe("true");
      fireEvent.change(screen.getByTestId("add-row-source"), { target: { value: "ja" } });
      expect(submit().disabled).toBe(false);
      fireEvent.click(submit());
      await waitFor(() => expect(fetchImpl.mock.calls.some(([url]) => url.includes("/api/queue/items"))).toBe(true));
      expect(queued(fetchImpl)).toEqual([{ path: "D:/a.mp4", target_lang: "zh-TW", source_lang: "ja" }]);
    });

    it("waits for the guess before a row with no language can be added", async () => {
      vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => undefined)));
      open(["D:/a.mp4"]);
      expect(submit().disabled).toBe(true);
      expect(screen.getByTestId("add-language-status").textContent).toBe("正在偵測影片語言，也可以直接在清單中選擇");
    });

    it("lets a picked row be added without waiting for its guess", async () => {
      const fetchImpl = vi.fn((url: string) =>
        url.includes("/api/languages/detect") ? new Promise<Response>(() => undefined) : Promise.resolve(new Response(JSON.stringify({ added: [], skipped: [] }), { status: 201 })),
      );
      vi.stubGlobal("fetch", fetchImpl);
      open(["D:/a.mp4"]);
      fireEvent.change(screen.getByTestId("add-row-source"), { target: { value: "en" } });
      expect(submit().textContent).toBe("不等偵測，直接加入");
      fireEvent.click(submit());
      await waitFor(() => expect(fetchImpl.mock.calls.some(([url]) => url.includes("/api/queue/items"))).toBe(true));
      expect(queued(fetchImpl)).toEqual([{ path: "D:/a.mp4", target_lang: "zh-TW", source_lang: "en" }]);
    });

    it("asks once before it adds a pick that differs from what was heard", async () => {
      const fetchImpl = stubFetch(guess("ja"));
      render(<AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.mp4"], ["zh-TW"], "en")} onClose={() => undefined} onAdded={() => undefined} />);
      await screen.findByTestId("add-row-hint");
      const added = () => fetchImpl.mock.calls.filter(([url]) => url.includes("/api/queue/items")).length;

      fireEvent.click(submit());
      expect(added()).toBe(0);
      expect(screen.getByTestId("add-language-status").textContent).toBe("有影片聽起來和你選的語言不一樣。再按一次，就照你選的語言加入。");
      expect(submit().textContent).toBe("照所選語言加入");
      /* the second click of a double click is no answer to what has just been said */
      fireEvent.click(submit());
      expect(added()).toBe(0);

      await act(() => new Promise<void>((resolve) => setTimeout(resolve, 700)));
      fireEvent.click(submit());
      await waitFor(() => expect(added()).toBe(1));
      expect(queued(fetchImpl)).toEqual([{ path: "D:/a.mp4", target_lang: "zh-TW", source_lang: "en" }]);
    });

    it("needs a language for a folder, whose videos it cannot hear", () => {
      stubFetch();
      open(["D:/clips"]);
      expect(screen.getByTestId("add-row-detect").textContent).toBe("資料夾裡的影片不會自動偵測，請選擇影片語言");
      expect(submit().disabled).toBe(true);
      fireEvent.change(screen.getByTestId("add-row-source"), { target: { value: "ja" } });
      expect(submit().disabled).toBe(false);
    });

    it("neither asks nor waits for a video that was processed before, and keeps its language", async () => {
      const fetchImpl = stubFetch();
      render(
        <AddDialog
          backend={backend}
          languages={languages}
          initial={rowsFor(["D:\\Talks\\A.mp4"], ["zh-TW"], null)}
          processed={new Map([[pathKey("d:/talks/a.mp4"), "ja"]])}
          onClose={() => undefined}
          onAdded={() => undefined}
        />,
      );
      expect(rowSource()).toBe("ja");
      expect((screen.getByTestId("add-row-source") as HTMLSelectElement).disabled).toBe(true);
      fireEvent.click(submit());
      await waitFor(() => expect(fetchImpl.mock.calls.some(([url]) => url.includes("/api/queue/items"))).toBe(true));
      expect(queued(fetchImpl)).toEqual([{ path: "D:\\Talks\\A.mp4", target_lang: "zh-TW", source_lang: "ja" }]);
      expect(fetchImpl.mock.calls.some(([url]) => url.includes("/api/languages/detect"))).toBe(false);
    });

    it("does not ask about a folder", () => {
      const fetchImpl = stubFetch();
      open(["D:/clips"]);
      expect(fetchImpl).not.toHaveBeenCalled();
    });
  });
});

describe("the skipped list after adding", () => {
  const skippedBody = {
    added: [],
    skipped: [
      {
        path: "D:/a.txt",
        reason: "not a media file extension",
        reason_notices: [{ code: "batch.notMedia", params: {}, message: "not a media file extension" }],
      },
      {
        path: "D:/b.mp4",
        reason: "already in the batch as b.mp4 (running)",
        reason_notices: [{ code: "batch.alreadyIn", params: { item: "b.mp4", state: "running" }, message: "already in the batch as b.mp4 (running)" }],
      },
    ],
  };
  const addAndRead = async (ui: UiLanguage) => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(skippedBody), { status: 201 }))));
    render(
      <I18nProvider initial={ui}>
        <AddDialog backend={backend} languages={languages} initial={rowsFor(["D:/a.txt", "D:/b.mp4"], ["zh-TW"], "en")} onClose={() => undefined} onAdded={() => undefined} />
      </I18nProvider>,
    );
    fireEvent.click(screen.getByTestId("add-submit"));
    const list = await screen.findByTestId("add-skipped");
    return [...list.querySelectorAll("li")].map((li) => li.textContent);
  };

  it("words each reason in Traditional Chinese, and a state in the words of the batch list", async () => {
    expect(await addAndRead("zh-TW")).toEqual(["a.txt：副檔名不是影片或音訊格式", "b.mp4：已經在佇列中（項目 b.mp4，處理中）"]);
  });

  it("shows the English reasons in an English window", async () => {
    expect(await addAndRead("en")).toEqual(["a.txt: not a media file extension", "b.mp4: already in the batch as b.mp4 (running)"]);
  });
});
