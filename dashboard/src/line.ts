import type { Sample } from "./history";
import type { Window as Limit } from "./usage";

const MINUTE = 60_000;
/** Services report the same reset a few seconds apart from one reading to the next. */
const SAME_RESET = MINUTE;
/** An unused limit can look this much older than the reading. */
const CLOCK_ERROR = 5_000;
const SHORTEST_GAP = 90 * MINUTE;

export interface Point {
  at: number;
  /** Percent of the limit that is left. */
  left: number;
}

/** One run of a limit, from when it starts counting to its reset. */
export interface LimitWindow {
  start: number;
  /** When it was reset, or will be. */
  end: number;
  /** What was left at the reset. Undefined while it runs, or if no reading was close to it. */
  leftAtEnd?: number;
  /** Whether the service reset it before the time it had announced. */
  early: boolean;
}

/** What to draw for one limit. */
export interface Line {
  /** Unbroken stretches, one for each period between resets or missing readings. */
  strokes: Point[][];
  windows: LimitWindow[];
  /** The first reading of each time that nothing was left. */
  reached: number[];
}

export type Span = [from: number, to: number];

export function limitKey(limit: Limit): string {
  return `${limit.id}/${limit.scope}`;
}

/** The time without a reading after which we no longer claim to know the usage. */
export function longestStep(samples: Sample[]): number {
  const steps = samples.slice(1).map((s, i) => Date.parse(s.at) - Date.parse(samples[i]!.at));
  steps.sort((a, b) => a - b);
  const usual = steps[Math.floor(steps.length / 2)] ?? 0;
  // Older history keeps one reading an hour.
  return Math.max(SHORTEST_GAP, 3 * usual);
}

/** Periods between `from` and `to` without readings. */
export function findGaps(samples: Sample[], step: number, from: number, to: number): Span[] {
  const times = [
    from,
    ...samples.map((s) => Date.parse(s.at)).filter((t) => t > from && t < to),
    to,
  ];
  return times
    .slice(1)
    .map((time, i): Span => [times[i]!, time])
    .filter(([start, end]) => end - start > step);
}

interface Reading extends Point {
  /** Undefined while no window is running. */
  window?: { start: number; resetsAt: number };
}

/** Follow one limit through the readings. Everything comes from the values that were read. */
export function traceLimit(samples: Sample[], key: string, step: number): Line {
  const strokes: Point[][] = [];
  const windows: LimitWindow[] = [];
  const reached: number[] = [];
  let previous: Reading | undefined;

  for (const sample of samples) {
    const limit = sample.windows.find((w) => limitKey(w) === key);
    if (!limit) continue;
    const reading = read(Date.parse(sample.at), limit);
    const { at, left, window } = reading;
    const isNear = previous !== undefined && at - previous.at <= step;
    const reset = previous && findReset(previous, reading);

    if (reset) {
      const ended = windows.at(-1)!;
      ended.end = reset.at;
      ended.early = reset.early;
      if (isNear) {
        ended.leftAtEnd = previous!.left;
        strokes.at(-1)!.push({ at: reset.at, left: previous!.left });
      }
    }
    if (!isNear) strokes.push([]);
    else if (reset) strokes.push(reset.at < at ? [{ at: reset.at, left: 100 }] : []);
    strokes.at(-1)!.push({ at, left });
    if (left <= 0 && (reset || !previous || previous.left > 0)) reached.push(at);

    if (window && (reset || !previous?.window)) {
      const start = Math.max(window.start, windows.at(-1)?.end ?? -Infinity);
      windows.push({ start, end: window.resetsAt, early: false });
    } else if (window) {
      windows.at(-1)!.end = window.resetsAt;
    }
    previous = reading;
  }
  return { strokes, windows, reached };
}

function read(at: number, limit: Limit): Reading {
  const left = 100 - limit.used_percent;
  if (limit.resets_at === null || isUnused(limit, at)) return { at, left };
  const resetsAt = Date.parse(limit.resets_at);
  const { duration_minutes: minutes } = limit;
  return {
    at,
    left,
    window: { start: minutes === null ? at : resetsAt - minutes * MINUTE, resetsAt },
  };
}

/** Whether a limit had no running window when it was read. Its window starts when it is used. */
export function isUnused(limit: Limit, at: number): boolean {
  if (limit.used_percent > 0) return false;
  if (limit.resets_at === null || limit.duration_minutes === null) return true;
  // Codex reports an unused limit as if its window started at the moment of each reading.
  return Date.parse(limit.resets_at) - limit.duration_minutes * MINUTE >= at - CLOCK_ERROR;
}

/** Percent left of a limit read at `readAt`. Undefined once it has reset, until it is read again. */
export function leftNow(limit: Limit, readAt: number, now: number): number | undefined {
  const isReset =
    limit.resets_at !== null && Date.parse(limit.resets_at) <= now && !isUnused(limit, readAt);
  return isReset ? undefined : Math.max(0, 100 - limit.used_percent);
}

/** When the window of a reading ended, if the next reading is not part of it. */
function findReset(before: Reading, after: Reading): { at: number; early: boolean } | undefined {
  if (!before.window) return undefined;
  const { resetsAt } = before.window;
  if (after.window && Math.abs(after.window.resetsAt - resetsAt) <= SAME_RESET) return undefined;
  if (resetsAt <= after.at) return { at: Math.max(resetsAt, before.at), early: false };
  // A new time without anything given back is a correction, not a reset.
  if (after.left <= before.left && after.left < 100) return undefined;
  const start = after.window?.start ?? 0;
  // Unless the next window tells when it started, we only know that it was before this reading.
  return { at: start > before.at && start < after.at ? start : after.at, early: true };
}

export function startOfDay(at: number): number {
  return new Date(at).setHours(0, 0, 0, 0);
}

/** Reduce a line to the lowest point of each day, breaking it at days without any. */
export function dailyLows(line: Line): Line {
  const days = new Map<number, Point>();
  for (const point of line.strokes.flat()) {
    const day = startOfDay(point.at);
    const lowest = days.get(day);
    if (!lowest || point.left < lowest.left) days.set(day, point);
  }
  const strokes: Point[][] = [];
  let previous: number | undefined;
  for (const [day, point] of days) {
    if (
      previous === undefined ||
      new Date(previous).setDate(new Date(previous).getDate() + 1) !== day
    ) {
      strokes.push([]);
    }
    strokes.at(-1)!.push(point);
    previous = day;
  }
  const shown = new Set(strokes.flat().map((point) => point.at));
  return { strokes, windows: line.windows, reached: line.reached.filter((at) => shown.has(at)) };
}
