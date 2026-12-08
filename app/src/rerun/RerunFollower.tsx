import { useEffect } from "react";
import type { Backend } from "../api/client";
import type { JobView } from "../progress/job";
import { useJob } from "../progress/useJob";

/** Follows a rerun whatever screen is shown. Keyed by the job, so a view is never that of an earlier one. */
export function RerunFollower({ backend, jobId, onView }: { backend: Backend; jobId: string; onView: (jobId: string, view: JobView) => void }) {
  const view = useJob(backend, jobId);
  useEffect(() => {
    onView(jobId, view);
  }, [jobId, view, onView]);
  return null;
}
