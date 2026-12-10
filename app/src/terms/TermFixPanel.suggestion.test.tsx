// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { FixReport } from "../api/termLists";
import { I18nProvider } from "../i18n/I18nProvider";
import type { Locale } from "../i18n/locale";
import { TermFixPanel } from "./TermFixPanel";

afterEach(cleanup);

const REPORT: FixReport = {
  lang: "zh-TW",
  madeAtMs: 1,
  looked: 1,
  unchecked: 0,
  auto: false,
  fixes: [{ id: 1, before: "德德大王", after: "帝帝帝大王", terms: ["帝帝帝大王"], suggested: true, state: "suggested" }],
};

const SAYS: Record<Locale, { state: string; apply: string }> = {
  "zh-TW": { state: "建議，尚未套用", apply: "套用" },
  "zh-CN": { state: "建议，尚未应用", apply: "应用" },
  en: { state: "Suggestion, not applied yet", apply: "Apply" },
  ja: { state: "提案（まだ適用していません）", apply: "適用" },
};

describe("a suggestion in the review of a correction", () => {
  it.each(Object.keys(SAYS) as Locale[])("says in %s that the line is not changed until it is applied", (locale) => {
    render(
      <I18nProvider initial={locale}>
        <TermFixPanel report={REPORT} cues={[]} onSeek={() => undefined} onUndo={() => undefined} onRedo={() => undefined} onDone={() => undefined} acting={false} />
      </I18nProvider>,
    );
    expect(screen.getByTestId("term-fix-state-1").textContent).toBe(SAYS[locale].state);
    expect(screen.getByTestId("term-fix-apply-1").textContent).toBe(SAYS[locale].apply);
  });
});
