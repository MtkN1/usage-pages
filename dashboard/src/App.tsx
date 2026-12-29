import { useEffect, useState } from "react";
import { CurrentWindows } from "./CurrentWindows";
import type { Sample, UsageHistory } from "./history";
import { arrangeLimits, isShort, limitLabel, type ShownProvider } from "./limit";
import { leftNow, limitKey } from "./line";
import { Alert, Left, LimitReached, Time } from "./parts";
import { Key, Timeline } from "./Timeline";
import { daysLeft, formatDateTime } from "./time";
import type { Login, Usage } from "./usage";

const REFRESH_INTERVAL = 60_000;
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
  const providers = usage?.providers.map((provider) => ({
    ...provider,
    windows: arrangeLimits(provider.windows),
    readAt: provider.fetched_at === null ? now : Date.parse(provider.fetched_at),
  }));
  const samples = data?.history.samples ?? [];
  const withWindows = providers?.filter(({ windows }) => windows.length > 0) ?? [];
  return (
    <main>
      <header className="page-header">
        <h1>AI usage</h1>
        {usage && <Time prefix="Updated" date={usage.generated_at} now={now} />}
      </header>
      {failed && <p className="notice">Could not load the latest usage.</p>}
      {providers?.length === 0 && <p className="notice">No service is set up yet.</p>}
      {import.meta.env.DEV && <p className="notice">Sample data. This is not real usage.</p>}
      {withWindows.length > 0 && <CurrentWindows providers={withWindows} now={now} />}
      {providers && providers.length > 0 && (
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
        {providers?.map((provider) => (
          <Provider
            key={provider.id}
            provider={provider}
            samples={samples.filter((s) => s.provider === provider.id)}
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
  provider: ShownProvider;
  samples: Sample[];
  days: number;
  now: number;
}) {
  const limits = provider.windows;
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
          <ul className="legend">
            {limits.map((limit) => {
              const left = leftNow(limit, provider.readAt, now);
              return (
                <li key={limitKey(limit)}>
                  <span>
                    <Key series={limit.series} /> {limitLabel(limit)}
                  </span>
                  <span className={left === undefined ? "muted" : "legend-left"}>
                    {left === undefined ? "Not read since reset" : <Left percent={left} />}
                  </span>
                  {left === 0 && <LimitReached />}
                </li>
              );
            })}
          </ul>
          <Timeline name={provider.name} limits={limits} samples={samples} days={days} now={now} />
          {days === 30 && limits.some(isShort) && (
            <p className="muted">
              {limits.filter(isShort).map(limitLabel).join(", ")} shows the lowest value of each
              day.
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
