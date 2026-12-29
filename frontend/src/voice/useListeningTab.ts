import { useEffect, useState } from "react";

const LOCK_NAME = "pralaya-microphone";

/**
 * Only one tab may listen: two would each hear, send and answer the same sentence.
 * The tab in use takes over; when it closes, another one picks up.
 */
export function useListeningTab(wanted: boolean): boolean {
  const supported = typeof navigator !== "undefined" && Boolean(navigator.locks);
  const [listening, setListening] = useState(false);

  useEffect(() => {
    if (!wanted || !supported) return;
    let stopped = false;
    let held = false;
    let release = () => {};
    let queue = new AbortController();

    const hold = () => {
      if (stopped) return;
      held = true;
      setListening(true);
      return new Promise<void>((resolve) => {
        release = resolve;
      });
    };
    const lost = () => {
      held = false;
      if (stopped) return;
      setListening(false);
      waitForTurn();
    };
    const waitForTurn = () => {
      queue = new AbortController();
      const { signal } = queue;
      navigator.locks.request(LOCK_NAME, { signal }, hold).catch(() => {
        if (!signal.aborted) lost();
      });
    };
    const takeOver = () => {
      if (held || stopped || document.visibilityState !== "visible") return;
      queue.abort();
      navigator.locks.request(LOCK_NAME, { steal: true }, hold).catch(lost);
    };

    waitForTurn();
    takeOver();
    window.addEventListener("focus", takeOver);
    window.addEventListener("pointerdown", takeOver);
    document.addEventListener("visibilitychange", takeOver);
    return () => {
      stopped = true;
      queue.abort();
      release();
      setListening(false);
      window.removeEventListener("focus", takeOver);
      window.removeEventListener("pointerdown", takeOver);
      document.removeEventListener("visibilitychange", takeOver);
    };
  }, [wanted, supported]);

  return wanted && (listening || !supported);
}
