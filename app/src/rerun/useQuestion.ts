import { useEffect, useState } from "react";
import { useT } from "../i18n/I18nProvider";
import type { Said } from "../i18n/notice";
import { useHold } from "./useHold";
import { whyFailed } from "./words";

/**
 * A question before subtitles are replaced. The project can change while it is open, so `read` answers
 * what to say, and is asked again at the confirm. `act` runs only when both answers say the same by
 * `told`; else the question shows the new one and waits for another confirm.
 *
 * `read` is memoized on the choice it reads for, and an answer belongs to the `read` that gave it.
 */
export function useQuestion<T>(read: () => Promise<T>, told: (facts: T) => unknown) {
  const { t } = useT();
  const [answer, setAnswer] = useState<{ readonly read: () => Promise<T>; readonly facts: T } | null>(null);
  const [refusal, setRefusal] = useState<Said | null>(null);
  const [changed, setChanged] = useState(false);
  const [busy, setBusy] = useState(false);
  const { hold, held } = useHold();

  useEffect(() => {
    let alive = true;
    setRefusal(null);
    setChanged(false);
    read().then(
      (facts) => alive && setAnswer({ read, facts }),
      (e: unknown) => alive && setRefusal(whyFailed(e, t)),
    );
    return () => {
      alive = false;
    };
  }, [read, t]);

  const facts = answer?.read === read ? answer.facts : null;

  const confirm = async (act: (facts: T) => Promise<void>, onRefused?: () => Promise<void>) => {
    if (facts === null || held()) return;
    setBusy(true);
    setRefusal(null);
    setChanged(false);
    try {
      const now = await read();
      if (JSON.stringify(told(now)) === JSON.stringify(told(facts))) {
        await act(now);
        return;
      }
      setAnswer({ read, facts: now });
      setChanged(true);
      hold();
    } catch (e) {
      setRefusal(whyFailed(e, t));
      await onRefused?.();
    }
    setBusy(false);
  };

  /** `latest` may belong to an earlier choice, so it serves the controls and never the confirm. */
  return { facts, latest: answer?.facts ?? null, refusal, changed, busy, confirm };
}
