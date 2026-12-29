import type { ProviderUsage, Window as Limit } from "./usage";

export interface ShownLimit extends Limit {
  /** The number of the limit's color, the same in every part of the page. */
  series: number;
}

export interface ShownProvider extends ProviderUsage {
  windows: ShownLimit[];
  /** When the limits were read. */
  readAt: number;
}

/** Give each limit its color, and put the shortest first. Limits of unknown length go last. */
export function arrangeLimits(limits: Limit[]): ShownLimit[] {
  return limits
    .toSorted((a, b) => colorRank(a) - colorRank(b))
    .map((limit, index) => ({ ...limit, series: index + 1 }))
    .sort((a, b) => minutes(a) - minutes(b));
}

/** The first color is for the weekly limit of the whole plan, the second for a short limit. */
function colorRank(limit: Limit): number {
  if (limit.scope !== null) return 2;
  return isShort(limit) ? 1 : 0;
}

function minutes(limit: Limit): number {
  return limit.duration_minutes ?? Number.MAX_VALUE;
}

export function isShort(limit: Limit): boolean {
  return limit.duration_minutes !== null && limit.duration_minutes < 24 * 60;
}

export function limitLabel({ duration_minutes: minutes, id, scope }: Limit): string {
  let period: string;
  if (minutes === null) period = sentenceCase(id.replaceAll("_", " "));
  else if (minutes === 7 * 24 * 60) period = "Weekly";
  else if (minutes >= 28 * 24 * 60 && minutes <= 31 * 24 * 60) period = "Monthly";
  else if (minutes % (24 * 60) === 0) period = `${minutes / (24 * 60)}-day`;
  else if (minutes % 60 === 0) period = `${minutes / 60}-hour`;
  else period = `${minutes}-minute`;
  return scope ? `${period} · ${scope}` : period;
}

/** The length of the limit's window in a few characters, such as "5h" or "7d". */
export function shortPeriod({ duration_minutes: minutes }: Limit): string {
  if (minutes === null) return "";
  if (minutes % (24 * 60) === 0) return `${minutes / (24 * 60)}d`;
  return minutes % 60 === 0 ? `${minutes / 60}h` : `${minutes}m`;
}

function sentenceCase(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
