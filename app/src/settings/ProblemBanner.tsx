import { TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import type { Backend } from "../api/client";
import { useT } from "../i18n/I18nProvider";
import { word } from "../i18n/notice";
import type { Said } from "../i18n/said";
import { dismissProblems, fetchProblems } from "../manage/api";

/**
 * What the backend set aside because it could not read it. It stays until dismissed. It is asked for
 * again after each change of `screen` or of the queue, since opening or queueing a video can set a
 * damaged project aside, whether or not the import then succeeds, and a finished item can say that
 * its video did not reach its playlist.
 */
export function ProblemBanner({ backend, screen, queued, finished }: { backend: Backend; screen: object; queued: number; finished: number }) {
  const { t, locale } = useT();
  const [problems, setProblems] = useState<readonly Said[]>([]);

  useEffect(() => {
    let alive = true;
    fetchProblems(backend).then(
      (found) => alive && setProblems(found),
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, [backend, screen, queued, finished]);

  if (problems.length === 0) return null;
  return (
    <section className="update-banner" role="alert" data-testid="problem-banner" aria-label={t("problems.label")}>
      <span className="badge-icon" aria-hidden>
        <TriangleAlert />
      </span>
      <div className="update-banner-body">
        {problems.map((problem) => (
          <p key={problem.text} className="update-banner-head">
            {word(problem, locale)}
          </p>
        ))}
      </div>
      <div className="update-banner-actions">
        <button type="button" className="ghost" data-testid="problem-dismiss" onClick={() => void dismissProblems(backend).then(setProblems, () => undefined)}>
          {t("problems.dismiss")}
        </button>
      </div>
    </section>
  );
}
