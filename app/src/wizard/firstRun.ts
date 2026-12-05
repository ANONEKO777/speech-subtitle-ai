import type { Setup } from "../manage/types";

export const SKIPPED_KEY = "vst.wizard.skipped";

/**
 * The wizard is for a machine that cannot run the active profile yet: anything it needs is missing,
 * a program as much as a model. A person who left the wizard is not asked again, and the home screen
 * keeps saying what is missing.
 */
export function needsWizard(setup: Setup, skipped: boolean): boolean {
  return !skipped && setup.missing.length > 0;
}
