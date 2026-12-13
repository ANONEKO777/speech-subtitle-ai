import { type Backend, asRecord, call } from "../api/client";
import type { Target } from "../api/targets";

/** What a video language needs on the machine beyond the speech model of the profile (`Need` in `backend/core/source_langs.py`). */
export type Need = "gpu" | "engine_files";

/** One video language as `GET /api/languages` describes it in `sources`: what it can be translated into, and whether this machine can process it now. */
export interface SupportedSource {
  readonly code: string;
  readonly name: string;
  readonly nativeName: string;
  readonly defaultTarget: string;
  /** Null when this machine can process it now, else the backend's reason code (`cpu`, `missing_files`). */
  readonly reason: string | null;
  readonly needs: readonly Need[];
  /** The speech engine of its own that it needs, or null for the one of the profile. */
  readonly engine: string | null;
  readonly targets: readonly Target[];
}

const NEEDS: readonly Need[] = ["gpu", "engine_files"];
const isNeed = (v: unknown): v is Need => NEEDS.includes(v as Need);
const text = (v: unknown): string | null => (typeof v === "string" ? v : null);

function parseTarget(item: unknown): Target[] {
  const t = asRecord(item);
  const code = text(t?.["code"]);
  if (code === null) return [];
  return [{ code, name: text(t?.["name"]) ?? code, nativeName: text(t?.["native_name"]) ?? code, experimental: t?.["experimental"] === true }];
}

export function parseSupport(sources: unknown): readonly SupportedSource[] {
  if (!Array.isArray(sources)) return [];
  return (sources as unknown[]).flatMap((item): SupportedSource[] => {
    const s = asRecord(item);
    const code = text(s?.["code"]);
    if (code === null || !Array.isArray(s?.["targets"])) return [];
    return [
      {
        code,
        name: text(s["name"]) ?? code,
        nativeName: text(s["native_name"]) ?? code,
        defaultTarget: text(s["default_target"]) ?? "",
        reason: s["available"] === false ? (text(s["reason"]) ?? "unknown") : null,
        needs: Array.isArray(s["needs"]) ? (s["needs"] as unknown[]).filter(isNeed) : [],
        engine: text(s["engine"]),
        targets: (s["targets"] as unknown[]).flatMap(parseTarget),
      },
    ];
  });
}

export async function fetchSupport(b: Backend): Promise<readonly SupportedSource[]> {
  return parseSupport(asRecord(await call(b, "/api/languages"))?.["sources"]);
}
