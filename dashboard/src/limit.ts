import type { Window } from "./usage";

export function limitLabel({ duration_minutes: minutes, id, scope }: Window): string {
  let period: string;
  if (minutes === null) period = id.replaceAll("_", " ");
  else if (minutes === 7 * 24 * 60) period = "Weekly";
  else if (minutes % (24 * 60) === 0) period = `${minutes / (24 * 60)}-day`;
  else if (minutes % 60 === 0) period = `${minutes / 60}-hour`;
  else period = `${minutes}-minute`;
  return scope ? `${period} · ${scope}` : period;
}
