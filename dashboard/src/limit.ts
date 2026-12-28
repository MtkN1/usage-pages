import type { Window as Limit } from "./usage";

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
