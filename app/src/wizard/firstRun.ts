import { toDownload } from "../manage/localBuild";
import type { Setup } from "../manage/types";

export const SKIPPED_KEY = "vst.wizard.skipped";

/**
 * The wizard is for a machine that lacks something the app can download for the active profile, a
 * program as much as a model. A program this machine has to build itself does not open it, because
 * the wizard cannot supply that one. A person who left the wizard is not asked again. In both cases
 * the home screen keeps saying what is missing.
 */
export function needsWizard(setup: Setup, skipped: boolean): boolean {
  return !skipped && toDownload(setup.missing).length > 0;
}
