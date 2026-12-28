import { useEffect, useState } from "react";
import type { Sample, UsageHistory } from "./history";
import { limitLabel } from "./limit";
import { isUnused, limitKey } from "./line";
import { isShort, Key, Timeline } from "./Timeline";
import { daysLeft, formatDateTime, timeAgo, timeLeft } from "./time";
import type { Login, ProviderUsage, Usage, Window as Limit } from "./usage";

const REFRESH_INTERVAL = 60_000;
const NEARLY_USED_UP = 10;
const RENEW_SOON_DAYS = 7;
const RANGES = [
  { days: 1, label: "24 hours" },
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
];

export function App() {
  const [data, setData] = useState<{ usage: Usage; history: UsageHistory }>();
  const [days, setDays] = useState(1);
  const [failed, setFailed] = useState(false);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    async function refresh() {
      setNow(Date.now());
      try {
        const [usage, history] = await Promise.all([
          load<Usage>("usage"),
          load<UsageHistory>("history"),
        ]);
        setData({ usage, history });
        setFailed(false);
      } catch {
        setFailed(true);
      }
    }
    void refresh();
    const timer = setInterval(refresh, REFRESH_INTERVAL);
    return () => clearInterval(timer);
  }, []);

  const usage = data?.usage;
  return (
    <main>
      <header className="page-header">
        <h1>AI usage</h1>
        {usage && <Time prefix="Updated" date={usage.generated_at} now={now} />}
      </header>
      {failed && <p className="notice">Could not load the latest usage.</p>}
      {usage?.providers.length === 0 && (
        <p className="notice">No service is set up yet.</p>
      )}
      {import.meta.env.DEV && <p className="notice">Sample data. This is not real usage.</p>}
      {data && data.usage.providers.length > 0 && (
        <fieldset className="ranges">
          <legend>Period</legend>
          {RANGES.map((range) => (
            <label key={range.days}>
              <input
                type="radio"
                name="range"
                checked={days === range.days}
                onChange={() => setDays(range.days)}
              />
              {range.label}
            </label>
          ))}
        </fieldset>
      )}
      <div className="providers">
        {data?.usage.providers.map((provider) => (
          <Provider
            key={provider.id}
            provider={provider}
            samples={data.history.samples.filter((s) => s.provider === provider.id)}
            days={days}
            now={now}
          />
        ))}
      </div>
    </main>
  );
}

async function load<T>(name: string): Promise<T> {
  const response = await fetch(`./data/${name}.json`, { cache: "no-cache" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function Provider({
  provider,
  samples,
  days,
  now,
}: {
  provider: ProviderUsage;
  samples: Sample[];
  days: number;
  now: number;
}) {
  // Colors follow this order, so keep it the same for every period.
  const limits = provider.windows.toSorted((a, b) => rank(a) - rank(b));
  return (
    <section className="card">
      <header>
        <h2>{provider.name}</h2>
        {provider.status === "error" && (
          <span className="muted">
            {provider.fetched_at ? (
              <Time prefix="Last read" date={provider.fetched_at} now={now} />
            ) : (
              "Not read yet"
            )}
          </span>
        )}
      </header>
      {limits.length > 0 && (
        <>
          <div className="limits">
            {limits.map((limit, index) => (
              <CurrentLimit
                key={limitKey(limit)}
                limit={limit}
                index={index}
                readAt={provider.fetched_at}
                now={now}
              />
            ))}
          </div>
          <Timeline name={provider.name} limits={limits} samples={samples} days={days} now={now} />
          {days === 30 && limits.some(isShort) && (
            <p className="muted">
              {limits.filter(isShort).map(limitLabel).join(", ")} shows the lowest value of each day.
            </p>
          )}
        </>
      )}
      {provider.status === "ok" && provider.windows.length === 0 && (
        <p className="muted">This plan reports no limits right now.</p>
      )}
      <footer>
        <LoginStatus login={provider.login} now={now} />
      </footer>
    </section>
  );
}

/** The weekly limit for the whole plan first, then short limits, then the rest. */
function rank(limit: Limit): number {
  if (limit.scope !== null) return 2;
  return isShort(limit) ? 1 : 0;
}

/** Names a line of the chart and shows where it is now. */
function CurrentLimit({
  limit,
  index,
  readAt,
  now,
}: {
  limit: Limit;
  index: number;
  readAt: string | null;
  now: number;
}) {
  const unused = readAt !== null && isUnused(limit, Date.parse(readAt));
  // Once a limit resets, the last reading no longer says anything about it.
  const isReset = !unused && limit.resets_at !== null && Date.parse(limit.resets_at) <= now;
  const left = Math.max(0, Math.round(100 - limit.used_percent));
  return (
    <div className="limit">
      <h3>
        <Key index={index} /> {limitLabel(limit)}
      </h3>
      {isReset ? (
        <p className="muted">Not read since reset</p>
      ) : (
        <p>
          <strong>{left}%</strong> <span className="muted">left</span>
        </p>
      )}
      {unused && <p className="muted">Starts when used</p>}
      {!unused && limit.resets_at && (
        <p className="muted" title={formatDateTime(limit.resets_at)}>
          {isReset
            ? `Reset ${formatDateTime(limit.resets_at)}`
            : `Resets in ${timeLeft(limit.resets_at, now)}`}
        </p>
      )}
      {!isReset && left <= NEARLY_USED_UP && (
        <Alert>{left === 0 ? "Limit reached" : "Nearly used up"}</Alert>
      )}
    </div>
  );
}

function LoginStatus({ login, now }: { login: Login; now: number }) {
  if (login.status === "required") return <Alert>Sign-in ended. Sign in again.</Alert>;
  if (login.renew_by) {
    const days = daysLeft(login.renew_by, now);
    const text = days === 0 ? "Sign in again today" : `Sign in again within ${days} days`;
    if (days <= RENEW_SOON_DAYS) return <Alert>{text}</Alert>;
    return (
      <span className="muted" title={formatDateTime(login.renew_by)}>
        {text}
      </span>
    );
  }
  if (login.refreshed_at) {
    return (
      <span className="muted">
        <Time prefix="Sign-in refreshed" date={login.refreshed_at} now={now} />
      </span>
    );
  }
  return null;
}

function Alert({ children }: { children: string }) {
  return (
    <span className="alert">
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <path d="M8 1.5 15 14H1z" />
      </svg>
      {children}
    </span>
  );
}

function Time({ prefix, date, now }: { prefix: string; date: string; now: number }) {
  return (
    <time className="muted" dateTime={date} title={formatDateTime(date)}>
      {prefix} {timeAgo(date, now)}
    </time>
  );
}
