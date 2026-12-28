import { formatDateTime, timeAgo } from "./time";

export function Alert({ children }: { children: string }) {
  return (
    <span className="alert">
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <path d="M8 1.5 15 14H1z" />
      </svg>
      {children}
    </span>
  );
}

export function Time({ prefix, date, now }: { prefix: string; date: string; now: number }) {
  return (
    <time className="muted" dateTime={date} title={formatDateTime(date)}>
      {prefix} {timeAgo(date, now)}
    </time>
  );
}
