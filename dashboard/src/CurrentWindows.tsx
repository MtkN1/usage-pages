import { limitLabel, type ShownLimit, type ShownProvider } from "./limit";
import { isUnused, leftNow, limitKey } from "./line";
import { Left, LimitReached, Time } from "./parts";
import { Key } from "./Timeline";
import { formatDateTime, MINUTE, timeLeft } from "./time";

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
                readAt={provider.readAt}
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
  const left = leftNow(limit, readAt, now);
  const percentOfTime =
    resetsAt === null || limit.duration_minutes === null
      ? undefined
      : ((Date.parse(resetsAt) - now) / (limit.duration_minutes * MINUTE)) * 100;
  return (
    <li className={`series-${limit.series}`}>
      <span className="current-name">
        <span>
          <Key series={limit.series} /> {limitLabel(limit)}
        </span>
        {left === 0 && <LimitReached />}
      </span>
      {left === undefined ? (
        <span className="current-unread muted">Not read since reset</span>
      ) : (
        <>
          <span className="current-bars" aria-hidden="true">
            <Bar className="limit-bar" left={left} />
            {percentOfTime !== undefined && <Bar className="time-bar" left={percentOfTime} />}
          </span>
          <span className="current-left">
            <Left percent={left} />
          </span>
          <span className="current-time" title={resetsAt ? formatDateTime(resetsAt) : undefined}>
            {unused && "Not started"}
            {resetsAt && `${timeLeft(resetsAt, now)} left`}
          </span>
        </>
      )}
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
