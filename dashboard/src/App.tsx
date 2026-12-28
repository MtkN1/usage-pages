import { useEffect, useState } from "react";
import type { Sample, UsageHistory } from "./history";
import { limitLabel } from "./limit";
import { limitKey } from "./line";
import { isShort, Key, Timeline } from "./Timeline";
import { daysLeft, formatDateTime, timeAgo, timeLeft } from "./time";
import type { Login, ProviderUsage, Usage, Window } from "./usage";

const REFRESH_INTERVAL = 60_000;
const NEARLY_USED_UP = 90;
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
  const windows = provider.windows.toSorted((a, b) => rank(a) - rank(b));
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
      {windows.length > 0 && (
        <>
          <div className="limits">
            {windows.map((window, index) => (
              <Limit key={limitKey(window)} window={window} index={index} now={now} />
            ))}
          </div>
          <Timeline name={provider.name} windows={windows} samples={samples} days={days} now={now} />
          {days === 30 && windows.some(isShort) && (
            <p className="muted">
              {windows.filter(isShort).map(limitLabel).join(", ")} shows the highest value of each day.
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
function rank(window: Window): number {
  if (window.scope !== null) return 2;
  return isShort(window) ? 1 : 0;
}

/** Names a line of the chart and shows where it is now. */
function Limit({ window, index, now }: { window: Window; index: number; now: number }) {
  // Once a limit resets, the last reading no longer says anything about it.
  const isReset = window.resets_at !== null && Date.parse(window.resets_at) <= now;
  const used = Math.round(window.used_percent);
  return (
    <div className="limit">
      <h3>
        <Key index={index} /> {limitLabel(window)}
      </h3>
      {isReset ? (
        <p className="muted">Not read since reset</p>
      ) : (
        <p>
          <strong>{used}%</strong> <span className="muted">used</span>
        </p>
      )}
      {window.resets_at && (
        <p className="muted" title={formatDateTime(window.resets_at)}>
          {isReset
            ? `Reset ${formatDateTime(window.resets_at)}`
            : `Resets in ${timeLeft(window.resets_at, now)}`}
        </p>
      )}
      {!isReset && used >= NEARLY_USED_UP && (
        <Alert>{used >= 100 ? "Limit reached" : "Nearly used up"}</Alert>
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
