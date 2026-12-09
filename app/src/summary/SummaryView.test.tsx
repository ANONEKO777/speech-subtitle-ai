// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import { SummaryView } from "./SummaryView";

const NOTES = {
  "zh-TW": "摘要由 AI 產生，內容可能有誤，請以原片為準",
  "zh-CN": "摘要由 AI 生成，内容可能有误，请以原片为准",
  ja: "要約は AI が生成したものです。誤りが含まれる場合があるため、元の動画で確認してください",
  en: "AI-generated summary. It may contain errors, so go by the original video.",
} as const;

function view(locale: keyof typeof NOTES, markdown: string | null, failed = false) {
  return render(
    <I18nProvider initial={locale}>
      <SummaryView markdown={markdown} failed={failed} lang="ko" onSeek={() => undefined} onMake={() => undefined} blocked={null} />
    </I18nProvider>,
  );
}

afterEach(cleanup);

describe.each(Object.keys(NOTES) as (keyof typeof NOTES)[])("the AI note under a summary, %s window", (locale) => {
  it("follows the summary, in the window's words and not marked as the summary's language", () => {
    view(locale, "# Title\n\nWhat was said.");
    const note = screen.getByText(NOTES[locale]);
    expect(screen.getByTestId("summary").compareDocumentPosition(note)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(note.closest('[lang="ko"]')).toBeNull();
  });

  it.each([false, true])("is absent where there is no summary (failed: %s)", (failed) => {
    view(locale, null, failed);
    expect(screen.queryByText(NOTES[locale])).toBeNull();
  });
});
