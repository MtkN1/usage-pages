import { limitLabel, type ShownLimit, type ShownProvider } from "./limit";
import { isUnused, limitKey } from "./line";
import { findPace, type Pace } from "./pace";
import { Alert, Time } from "./parts";
import { Key } from "./Timeline";
import { formatDateTime, formatDuration, timeLeft } from "./time";

/** What is left of every limit, above the time that is left to use it. */
export function CurrentWindows({ providers, now }: { providers: ShownProvider[]; now: number }) {
  return (
    <section className="card current">
      <header>
        <h2>Current windows</h2>
        <p className="current-key muted">
          <span>
            <i className="limit-key" /> Limit left
          </span>
          <span>
            <i className="time-key" /> Time left
          </span>
        </p>
        {/* The forecasts are clear without it, so a narrow screen and screen readers go without. */}
        <span className="current-forecast muted" aria-hidden="true">
          At this pace
        </span>
      </header>
      {providers.map((provider) => (
        <div className="current-provider" key={provider.id}>
          <div>
            <h3>{provider.name}</h3>
            {provider.status === "error" && provider.fetched_at && (
              <Time prefix="Last read" date={provider.fetched_at} now={now} />
            )}
          </div>
          <ul>
            {provider.windows.map((limit) => (
              <CurrentWindow
                key={limitKey(limit)}
                limit={limit}
                readAt={provider.fetched_at === null ? now : Date.parse(provider.fetched_at)}
                now={now}
              />
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

function CurrentWindow({
  limit,
  readAt,
  now,
}: {
  limit: ShownLimit;
  readAt: number;
  now: number;
}) {
  const unused = isUnused(limit, readAt);
  const resetsAt = unused ? null : limit.resets_at;
  // Once a limit resets, the last reading no longer says anything about it.
  const isReset = resetsAt !== null && Date.parse(resetsAt) <= now;
  const left = isReset ? undefined : Math.max(0, Math.round(100 - limit.used_percent));
  const pace = findPace(limit, readAt, now);
  return (
    <li className={`series-${limit.series}`}>
      <span className="current-name">
        <Key series={limit.series} /> {limitLabel(limit)}
      </span>
      {left !== undefined && (
        <span className="current-bars" aria-hidden="true">
          <Bar className="limit-bar" left={left} />
          {pace && <Bar className="time-bar" left={pace.timeLeft} />}
        </span>
      )}
      <span className="current-left">
        {left !== undefined && (
          <>
            <strong>{left}%</strong> left
          </>
        )}
      </span>
      <span className="current-time" title={resetsAt ? formatDateTime(resetsAt) : undefined}>
        {resetsAt && !isReset && `${timeLeft(resetsAt, now)} left`}
      </span>
      <span className="current-forecast">
        {isReset && <span className="muted">Not read since reset</span>}
        {unused && <span className="muted">Starts when used</span>}
        {left === 0 && <Alert>Limit reached</Alert>}
        {pace && left !== 0 && <Forecast forecast={pace.forecast} />}
      </span>
    </li>
  );
}

/** Gets shorter from the right as less is left. */
function Bar({ className, left }: { className: string; left: number }) {
  return (
    <i className={className}>
      <i style={{ width: `${left}%` }} />
    </i>
  );
}

function Forecast({ forecast }: Pick<Pace, "forecast">) {
  if (!forecast) return <span className="muted">Just started</span>;
  if (forecast.kind === "even") return "On pace to use it all";
  if (forecast.kind === "over") return `~${Math.round(forecast.left)}% left over`;
  return <Alert>{`Runs out ${formatDuration(forecast.early)} early`}</Alert>;
}
