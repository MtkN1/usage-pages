import { isUnused } from "./line.ts";
import type { Window as Limit } from "./usage";

const MINUTE = 60_000;
/** Until this much of the time or of the limit is gone, a little work would decide the forecast. */
const TOO_LITTLE = 100 / 7;
/** Ending this close to 0%, or this close to the reset, counts as using it all. */
const NEARLY_ALL = 10;
const NEARLY_RESET = 5;

/** How the use of a running window compares with its time. */
export interface Pace {
  /** Percent of the window that is still to come. */
  timeLeft: number;
  /** Undefined while there is too little to tell from. */
  forecast?: Forecast;
}

/** How a window ends if usage goes on as it has since the window started. */
export type Forecast =
  | { kind: "over"; left: number }
  | { kind: "even" }
  /** `early` is the time from running out to the reset. */
  | { kind: "short"; early: number };

/** Undefined if no window is known to be running. */
export function findPace(limit: Limit, readAt: number, now: number): Pace | undefined {
  if (limit.resets_at === null || limit.duration_minutes === null) return undefined;
  const end = Date.parse(limit.resets_at);
  if (end <= now || isUnused(limit, readAt)) return undefined;
  const duration = limit.duration_minutes * MINUTE;
  const percentLeft = (at: number) => Math.max(0, Math.min(((end - at) / duration) * 100, 100));
  return {
    timeLeft: percentLeft(now),
    // The reading says nothing about the time since then.
    forecast: predict(limit.used_percent, 100 - percentLeft(readAt), duration),
  };
}

function predict(used: number, passed: number, duration: number): Forecast | undefined {
  if (used < TOO_LITTLE && passed < TOO_LITTLE) return undefined;
  if (used <= passed) {
    const left = 100 - (used / passed) * 100;
    return left < NEARLY_ALL ? { kind: "even" } : { kind: "over", left };
  }
  const early = 100 - (passed / used) * 100;
  return early < NEARLY_RESET
    ? { kind: "even" }
    : { kind: "short", early: (early / 100) * duration };
}
