import { asRecord } from "../api/client";
import { type Translate, tZhTW } from "../i18n";
import { type Said, plainText, saidField, saidList } from "../i18n/said";

export const STEPS = ["audio", "vad", "asr", "segment", "translate", "export", "summarize"] as const;
export type Step = (typeof STEPS)[number];

/** The name of a step for a run that translates into `target`: 翻譯成繁體中文, 翻譯成English. */
export const stepLabel = (step: Step, target: string, t: Translate = tZhTW): string => {
  switch (step) {
    case "translate":
      return t("progress.translateTo", { target });
    case "audio":
      return t("progress.step.audio");
    case "vad":
      return t("progress.step.vad");
    case "asr":
      return t("progress.step.asr");
    case "segment":
      return t("progress.step.segment");
    case "export":
      return t("progress.step.export");
    case "summarize":
      return t("progress.step.summarize");
  }
};

/** A whole run, one that translates a finished video into another language, or one that only makes the summary. */
export type RunKind = "full" | "target" | "summary";

/** The steps each kind of run does. The rest are kept from an earlier run. */
export const RUN_STEPS: Readonly<Record<RunKind, readonly Step[]>> = {
  full: STEPS,
  target: ["translate", "export", "summarize"],
  summary: ["summarize"],
};

/** Which of the languages a rerun of recognition is making now. */
export interface Part {
  readonly lang: string;
  readonly part: number;
  readonly parts: number;
}

const partOf = (o: Record<string, unknown> | null): { readonly part?: Part } =>
  typeof o?.["lang"] === "string" && typeof o["part"] === "number" && typeof o["parts"] === "number" ? { part: { lang: o["lang"], part: o["part"], parts: o["parts"] } } : {};

/** What the backend says about how it runs the job, such as why it is on the CPU. */
interface Warned {
  readonly warnings?: readonly Said[];
}

export type JobView =
  | ({ readonly kind: "waiting" } & Warned)
  | ({ readonly kind: "running"; readonly step: Step | null; readonly stepFraction: number; readonly overall: number; readonly part?: Part } & Warned)
  /** `outcome` is the event's whole data, for a job whose result is not a run's report. */
  | { readonly kind: "done"; readonly edits: EditsReport; readonly outcome?: Readonly<Record<string, unknown>> }
  /** `disconnected` is set when the event stream dropped: the window says so in its own language. */
  | { readonly kind: "failed"; readonly error: Said; readonly disconnected?: true }
  | { readonly kind: "cancelled" };

/** What the run did with the cues a person had corrected: put back over the new translation, or no longer fitting it. */
export interface EditsReport {
  readonly kept: number;
  readonly unmatched: number;
}

export const WAITING: JobView = { kind: "waiting" };

const carried = (view: JobView): Warned => ("warnings" in view && view.warnings ? { warnings: view.warnings } : {});

const isStep = (value: unknown): value is Step => STEPS.some((s) => s === value);

/** Folds one SSE event, or the local `disconnected` event, into the job view. Unknown events leave it unchanged. */
export function reduceJob(view: JobView, event: string, data: unknown): JobView {
  const o = asRecord(data);
  switch (event) {
    case "status": {
      const warnings = o ? saidList(o, "warnings") : [];
      return warnings.length > 0 && (view.kind === "waiting" || view.kind === "running") ? { ...view, warnings } : view;
    }
    case "progress": {
      const step = isStep(o?.["step"]) ? o["step"] : null;
      const fraction = typeof o?.["fraction"] === "number" ? o["fraction"] : 0;
      const overall = typeof o?.["overall"] === "number" ? o["overall"] : 0;
      return { kind: "running", step, stepFraction: fraction, overall, ...partOf(o), ...carried(view) };
    }
    case "done": {
      const report = asRecord(o?.["report"]);
      const count = (key: string) => (typeof report?.[key] === "number" ? report[key] : 0);
      return { kind: "done", edits: { kept: count("edits_kept"), unmatched: count("edits_unmatched") }, outcome: o ?? {} };
    }
    case "failed":
      return { kind: "failed", error: typeof o?.["error"] === "string" ? saidField(o, "error") : plainText("unknown error") };
    case "cancelled":
      return { kind: "cancelled" };
    case "disconnected":
      if (view.kind === "done" || view.kind === "failed" || view.kind === "cancelled") return view;
      return { kind: "failed", error: plainText("connection lost"), disconnected: true };
    default:
      return view;
  }
}
