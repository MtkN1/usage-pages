import { useEffect, useState } from "react";
import { daysLeft, formatDateTime, timeAgo, timeLeft } from "./time";
import type { Login, ProviderUsage, Usage, Window } from "./usage";

const REFRESH_INTERVAL = 60_000;
const NEARLY_USED_UP = 90;
const RENEW_SOON_DAYS = 7;

export function App() {
  const [usage, setUsage] = useState<Usage>();
  const [failed, setFailed] = useState(false);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    async function refresh() {
      setNow(Date.now());
      try {
        const response = await fetch("./data/usage.json", { cache: "no-cache" });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        setUsage(await response.json());
        setFailed(false);
      } catch {
        setFailed(true);
      }
    }
    void refresh();
    const timer = setInterval(refresh, REFRESH_INTERVAL);
    return () => clearInterval(timer);
  }, []);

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
      <div className="providers">
        {usage?.providers.map((provider) => (
          <Provider key={provider.id} provider={provider} now={now} />
        ))}
      </div>
    </main>
  );
}

function Provider({ provider, now }: { provider: ProviderUsage; now: number }) {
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
      {provider.windows.map((window) => (
        <Limit key={`${window.id}/${window.scope}`} window={window} now={now} />
      ))}
      {provider.status === "ok" && provider.windows.length === 0 && (
        <p className="muted">This plan reports no limits right now.</p>
      )}
      <footer>
        <LoginStatus login={provider.login} now={now} />
      </footer>
    </section>
  );
}

function Limit({ window, now }: { window: Window; now: number }) {
  const label = limitLabel(window);
  // Once a limit resets, the last reading no longer says anything about it.
  const isReset = window.resets_at !== null && Date.parse(window.resets_at) <= now;
  const used = Math.round(window.used_percent);
  const filled = isReset ? 0 : Math.min(window.used_percent, 100);

  return (
    <div className="limit">
      <div className="row">
        <h3>{label}</h3>
        {isReset ? (
          <span className="muted">Not read since reset</span>
        ) : (
          <span>
            <strong>{used}%</strong> <span className="muted">used</span>
          </span>
        )}
      </div>
      <div
        className="meter"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(filled)}
        aria-valuetext={isReset ? "Not read since reset" : `${used}% used`}
      >
        <div style={{ width: `${filled}%` }} />
      </div>
      <div className="row muted">
        <span>
          {window.resets_at &&
            (isReset
              ? `Reset ${formatDateTime(window.resets_at)}`
              : `Resets in ${timeLeft(window.resets_at, now)} · ${formatDateTime(window.resets_at)}`)}
        </span>
        {!isReset && used >= NEARLY_USED_UP && (
          <Alert>{used >= 100 ? "Limit reached" : "Nearly used up"}</Alert>
        )}
      </div>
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

function limitLabel({ duration_minutes: minutes, id, scope }: Window): string {
  let period: string;
  if (minutes === null) period = id.replaceAll("_", " ");
  else if (minutes === 7 * 24 * 60) period = "Weekly";
  else if (minutes % (24 * 60) === 0) period = `${minutes / (24 * 60)}-day`;
  else if (minutes % 60 === 0) period = `${minutes / 60}-hour`;
  else period = `${minutes}-minute`;
  return scope ? `${period} · ${scope}` : period;
}
