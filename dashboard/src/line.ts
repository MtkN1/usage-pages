import type { Sample } from "./history";
import type { Window } from "./usage";

const MINUTE = 60_000;
/** Services report the same reset a few seconds apart from one reading to the next. */
const SAME_RESET = MINUTE;
const SHORTEST_GAP = 90 * MINUTE;

export interface Point {
  at: number;
  used: number;
}

/** What to draw for one limit. */
export interface Line {
  /** Unbroken stretches, one for each period between resets or missing readings. */
  strokes: Point[][];
  /** How much was used when each period ended. */
  resets: Point[];
}

export type Span = [from: number, to: number];

export function limitKey(window: Window): string {
  return `${window.id}/${window.scope}`;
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
  const times = [from, ...samples.map((s) => Date.parse(s.at)).filter((t) => t > from && t < to), to];
  return times
    .slice(1)
    .map((time, i): Span => [times[i]!, time])
    .filter(([start, end]) => end - start > step);
}

export function traceLimit(samples: Sample[], key: string, step: number): Line {
  const strokes: Point[][] = [];
  const resets: Point[] = [];
  let previous: (Point & { resetsAt: number | null }) | undefined;

  for (const sample of samples) {
    const window = sample.windows.find((w) => limitKey(w) === key);
    if (!window) continue;
    const at = Date.parse(sample.at);
    const used = window.used_percent;
    const resetsAt = window.resets_at === null ? null : Date.parse(window.resets_at);

    if (!previous || at - previous.at > step) {
      strokes.push([]);
    } else {
      const reset = findReset(previous, { at, used, resetsAt });
      if (reset) {
        const end = { at: reset.at, used: previous.used };
        strokes.at(-1)!.push(end);
        resets.push(end);
        strokes.push([reset]);
      }
    }
    strokes.at(-1)!.push({ at, used });
    previous = { at, used, resetsAt };
  }
  return { strokes, resets };
}

type Reading = Point & { resetsAt: number | null };

/** Where the next period starts, if the limit was reset between two readings. */
function findReset(before: Reading, after: Reading): Point | undefined {
  if (before.resetsAt === null) return undefined;
  if (after.resetsAt !== null && Math.abs(after.resetsAt - before.resetsAt) <= SAME_RESET) {
    return undefined;
  }
  if (before.resetsAt <= after.at) return { at: Math.max(before.resetsAt, before.at), used: 0 };
  // Reset ahead of time. We only know that it happened before this reading.
  if (after.used < before.used) return { at: after.at, used: after.used };
  return undefined;
}

export function startOfDay(at: number): number {
  return new Date(at).setHours(0, 0, 0, 0);
}

/** Reduce a line to the highest point of each day, breaking it at days without any. */
export function dailyHighs(line: Line): Line {
  const days = new Map<number, Point>();
  for (const point of line.strokes.flat()) {
    const day = startOfDay(point.at);
    const highest = days.get(day);
    if (!highest || point.used > highest.used) days.set(day, point);
  }
  const strokes: Point[][] = [];
  let previous: number | undefined;
  for (const [day, point] of days) {
    if (previous === undefined || new Date(previous).setDate(new Date(previous).getDate() + 1) !== day) {
      strokes.push([]);
    }
    strokes.at(-1)!.push(point);
    previous = day;
  }
  return { strokes, resets: [] };
}
