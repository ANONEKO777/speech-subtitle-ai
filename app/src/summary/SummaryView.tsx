import { Fragment } from "react";
import { useT } from "../i18n/I18nProvider";
import { clock } from "../player/CueList";
import { type Block, type Inline, parseSummary } from "./parse";

function Inlines({ parts, onSeek }: { readonly parts: readonly Inline[]; readonly onSeek: (seconds: number) => void }) {
  const { t } = useT();
  return parts.map((part, i) => {
    switch (part.kind) {
      case "bold":
        return <strong key={i}>{part.text}</strong>;
      case "time":
        return (
          <button
            key={i}
            type="button"
            className="chapter-time"
            data-testid="chapter-time"
            data-seconds={part.seconds}
            title={t("summary.jump", { time: clock(part.seconds * 1000) })}
            onClick={() => onSeek(part.seconds)}
          >
            {part.label}
          </button>
        );
      case "text":
        return <Fragment key={i}>{part.text}</Fragment>;
    }
  });
}

function BlockView({ block, onSeek }: { readonly block: Block; readonly onSeek: (seconds: number) => void }) {
  switch (block.kind) {
    case "heading": {
      const Tag = block.level === 1 ? "h2" : "h3";
      return (
        <Tag className={`summary-h${block.level}`}>
          <Inlines parts={block.text} onSeek={onSeek} />
        </Tag>
      );
    }
    case "quote":
      return (
        <blockquote>
          <Inlines parts={block.text} onSeek={onSeek} />
        </blockquote>
      );
    case "list":
      return (
        <ul>
          {block.items.map((item, i) => (
            <li key={i} data-chapter={item[0]?.kind === "time"}>
              <Inlines parts={item} onSeek={onSeek} />
            </li>
          ))}
        </ul>
      );
    case "paragraph":
      return (
        <p>
          <Inlines parts={block.text} onSeek={onSeek} />
        </p>
      );
  }
}

interface Props {
  /** The summary text, null while that language has none. */
  readonly markdown: string | null;
  /** There is none because making it failed. */
  readonly failed?: boolean;
  /** The language the summary is written in. */
  readonly lang: string;
  readonly onSeek: (seconds: number) => void;
  /** Makes the summary this language lacks. */
  readonly onMake: () => void;
  /** Why it cannot be made now (a job is running on the project), or null. */
  readonly blocked: string | null;
}

export function SummaryView({ markdown, failed, lang, onSeek, onMake, blocked }: Props) {
  const { t } = useT();
  if (markdown === null) {
    return (
      <div className="summary-empty" data-testid="summary-empty">
        <p>{t(failed ? "summary.failed" : "summary.empty")}</p>
        <button type="button" className="primary" data-testid="summary-make" disabled={blocked !== null} onClick={onMake}>
          {t("summary.make")}
        </button>
        {blocked !== null && <p data-testid="summary-blocked">{blocked}</p>}
      </div>
    );
  }
  return (
    <>
      <article className="summary" data-testid="summary" lang={lang}>
        {parseSummary(markdown).map((block, i) => (
          <BlockView key={i} block={block} onSeek={onSeek} />
        ))}
      </article>
      <p className="summary-ai-note" data-testid="summary-ai-note">
        {t("summary.aiNote")}
      </p>
    </>
  );
}
