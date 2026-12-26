const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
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

/** The time left in at most two units, such as "2h 5m" or "3d 4h". */
export function timeLeft(date: string, now: number): string {
  const minutes = Math.max(1, Math.ceil((Date.parse(date) - now) / MINUTE));
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  if (days > 0) return hours > 0 ? `${days}d ${hours}h` : `${days}d`;
  if (hours > 0) return `${hours}h ${minutes % 60}m`;
  return `${minutes}m`;
}

export function daysLeft(date: string, now: number): number {
  return Math.max(0, Math.floor((Date.parse(date) - now) / DAY));
}

export function formatDateTime(date: string): string {
  return dateTime.format(new Date(date));
}
