import { limitLabel } from "./limit";
import { isUnused, limitKey } from "./line";
import { findPace, type Pace } from "./pace";
import { Alert, Time } from "./parts";
import { Key } from "./Timeline";
import { formatDateTime, formatDuration, timeLeft } from "./time";
import type { ProviderUsage, Window as Limit } from "./usage";

/** What is left of every limit, next to the time that is left to use it. */
export function CurrentWindows({ providers, now }: { providers: ProviderUsage[]; now: number }) {
  return (
    <section className="card current">
      <header>
        <h2>Current windows</h2>
        <p className="current-key muted">
          <span>
            <i className="bar-key" /> Limit left
          </span>
          <span>
            <i className="mark-key" /> Time left
          </span>
        </p>
        {/* On a narrow screen, and for screen readers, each value has its own words instead. */}
        <span className="current-left muted" aria-hidden="true">
          Left
        </span>
        <span className="current-reset muted" aria-hidden="true">
          Resets in
        </span>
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
            {provider.windows.map((limit, index) => (
              <CurrentWindow
                key={limitKey(limit)}
                limit={limit}
                index={index}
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
  index,
  readAt,
  now,
}: {
  limit: Limit;
  index: number;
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
    <li className={`series-${index + 1}`}>
      <span className="current-name">
        <Key index={index} /> {limitLabel(limit)}
      </span>
      <PaceBar left={left} timeLeft={pace?.timeLeft} />
      <span className="current-left">
        {left !== undefined && (
          <>
            <strong>{left}%</strong> <span className="unit muted">left</span>
          </>
        )}
      </span>
      <span className="current-reset" title={resetsAt ? formatDateTime(resetsAt) : undefined}>
        {resetsAt && !isReset && (
          <>
            <span className="unit">Resets in</span> {timeLeft(resetsAt, now)}
          </>
        )}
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

/** The mark is where the bar would end if the limit were used evenly until its reset. */
function PaceBar({ left, timeLeft }: { left: number | undefined; timeLeft: number | undefined }) {
  const part = (from: number, to: number) => ({ left: `${from}%`, width: `${to - from}%` });
  return (
    <span className="pace" aria-hidden="true">
      {left !== undefined && <i className="pace-left" style={part(0, left)} />}
      {left !== undefined && timeLeft !== undefined && (
        <>
          {left > timeLeft && <i className="pace-spare" style={part(timeLeft, left)} />}
          {left < timeLeft && <i className="pace-short" style={part(left, timeLeft)} />}
          <i className="pace-mark" style={{ left: `${timeLeft}%` }} />
        </>
      )}
    </span>
  );
}

function Forecast({ forecast }: Pick<Pace, "forecast">) {
  if (!forecast) return <span className="muted">Just started</span>;
  if (forecast.kind === "even") return "On pace to use it all";
  if (forecast.kind === "over") return `~${Math.round(forecast.left)}% left over`;
  return <Alert>{`Runs out ${formatDuration(forecast.early)} early`}</Alert>;
}
