const MINUTE = 60_000;
export const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

const relative = new Intl.RelativeTimeFormat("en", { numeric: "always" });
const dateTime = new Intl.DateTimeFormat("en", {
  weekday: "short",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

export function timeAgo(date: string, now: number): string {
  const passed = Math.max(0, now - Date.parse(date));
  if (passed < MINUTE) return "just now";
  if (passed < HOUR) return relative.format(-Math.floor(passed / MINUTE), "minute");
  if (passed < 2 * DAY) return relative.format(-Math.floor(passed / HOUR), "hour");
  return relative.format(-Math.floor(passed / DAY), "day");
}

export function timeLeft(date: string, now: number): string {
  return formatDuration(Date.parse(date) - now);
}

/** A length of time in at most two units, such as "2h 5m" or "3d 4h". */
export function formatDuration(duration: number): string {
  const minutes = Math.max(1, Math.ceil(duration / MINUTE));
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  if (days > 0) return hours > 0 ? `${days}d ${hours}h` : `${days}d`;
  if (hours > 0) return `${hours}h ${minutes % 60}m`;
  return `${minutes}m`;
}

const hour = new Intl.DateTimeFormat("en", { hour: "numeric" });
const weekday = new Intl.DateTimeFormat("en", { weekday: "short" });
const monthDay = new Intl.DateTimeFormat("en", { month: "short", day: "numeric" });

/** Round local times between two moments, as many as fit in the width. */
export function timeTicks(from: number, to: number, days: number, width: number) {
  const most = Math.max(2, Math.floor(width / 52));
  const unit = days === 1 ? HOUR : DAY;
  const steps = days === 1 ? [3, 4, 6, 12] : [1, 2, 3, 5, 7, 10];
  const step = steps.find((s) => (to - from) / (s * unit) <= most) ?? steps.at(-1)!;
  const formatDay = (date: Date) =>
    days <= 7 ? `${weekday.format(date)} ${date.getDate()}` : monthDay.format(date);

  // Step through local time, so that ticks stay on round hours when clocks change.
  const tick = new Date(days === 1 ? from : to);
  tick.setHours(0, 0, 0, 0);
  const ticks: { at: number; label: string }[] = [];
  const isInside = () => (days === 1 ? tick.getTime() <= to : tick.getTime() >= from);
  while (isInside()) {
    const at = tick.getTime();
    const isMidnight = tick.getHours() === 0;
    // Labels are centered, so leave out those that would be cut off.
    const margin = ((to - from) / width) * 20;
    if (at >= from && at <= to - margin) {
      ticks.push({ at, label: days === 1 && !isMidnight ? hour.format(tick) : formatDay(tick) });
    }
    if (days === 1) tick.setHours(tick.getHours() + step);
    else tick.setDate(tick.getDate() - step);
  }
  return ticks;
}

export function daysLeft(date: string, now: number): number {
  return Math.max(0, Math.floor((Date.parse(date) - now) / DAY));
}

export function formatDateTime(date: string | number): string {
  return dateTime.format(new Date(date));
}
