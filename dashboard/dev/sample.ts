import type { Sample, UsageHistory } from "../src/history";
import type { Login, Usage, Window } from "../src/usage";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const STEP = 16 * MINUTE;

interface Limit {
  id: string;
  scope: string | null;
  duration: number;
  /** Percent used in an hour of work. */
  rate: number;
}

const services: { id: string; name: string; login: (now: number) => Login; limits: Limit[] }[] = [
  {
    id: "codex",
    name: "ChatGPT (Codex)",
    login: (now) => ({ status: "ok", renew_by: null, refreshed_at: iso(now - 3 * DAY) }),
    limits: [
      { id: "primary", scope: null, duration: 5 * HOUR, rate: 11 },
      { id: "secondary", scope: null, duration: 7 * DAY, rate: 1.15 },
    ],
  },
  {
    id: "claude",
    name: "Claude",
    login: (now) => ({ status: "ok", renew_by: iso(now + 27 * DAY), refreshed_at: null }),
    limits: [
      { id: "session", scope: null, duration: 5 * HOUR, rate: 17 },
      { id: "weekly_all", scope: null, duration: 7 * DAY, rate: 1.35 },
      { id: "weekly_scoped", scope: "Opus", duration: 7 * DAY, rate: 0.6 },
    ],
  },
  {
    id: "grok",
    name: "Grok",
    login: (now) => ({ status: "ok", renew_by: null, refreshed_at: iso(now - 2 * HOUR) }),
    limits: [{ id: "weekly", scope: null, duration: 7 * DAY, rate: 1.6 }],
  },
];

/** How long ago Codex reset every limit ahead of time. */
const EARLY_RESET = 9 * HOUR;

/** Made-up usage up to now, with one outage and one early reset. */
export function sampleData(now: number): { usage: Usage; history: UsageHistory } {
  const samples: Sample[] = [];
  const providers = services.map(({ id, name, login, limits }, service) => {
    const random = generator(service + 1);
    const state = limits.map(() => ({ used: 0, resetsAt: 0 }));
    let pace = 0;
    let windows: Window[] = [];
    for (let at = now - 32 * DAY; at <= now - 6 * MINUTE; at += STEP) {
      if (random() < 0.12) pace = random() < workChance(at) ? 0.4 + random() * 1.4 : 0;
      windows = limits.map((limit, i) => {
        const current = state[i]!;
        const isResetEarly = id === "codex" && Math.abs(now - at - EARLY_RESET) < STEP / 2;
        if (at >= current.resetsAt || isResetEarly) {
          const isFirst = current.resetsAt === 0 && limit.duration > DAY && samples.length < 50;
          current.used = 0;
          // A limit starts when it is first used.
          current.resetsAt = pace > 0 && !isResetEarly ? at + limit.duration : 0;
          if (isFirst) current.resetsAt = now - (32.6 - service) * DAY + limit.duration;
        }
        // Codex reports an unused limit as if it started now. Claude reports no reset.
        const unused = id === "codex" ? at + limit.duration + 2000 : null;
        const growth = (pace * limit.rate * STEP) / HOUR;
        current.used = Math.min(100, current.used + growth);
        return {
          id: limit.id,
          scope: limit.scope,
          duration_minutes: limit.duration / MINUTE,
          used_percent: Math.round(current.used),
          resets_at: current.resetsAt || unused ? iso(current.resetsAt || unused!) : null,
        };
      });
      const age = now - at;
      const outage = age > 19 * HOUR && age < 21 * HOUR;
      const thinned = age > 14 * DAY && at % HOUR >= STEP;
      if (!outage && !thinned) samples.push({ provider: id, at: iso(at), windows });
    }
    const status = "ok" as const;
    return { id, name, status, fetched_at: iso(now - 6 * MINUTE), login: login(now), windows };
  });
  samples.sort((a, b) => a.at.localeCompare(b.at));
  return {
    usage: { schema_version: 1, generated_at: iso(now - 6 * MINUTE), providers },
    history: { schema_version: 1, samples },
  };
}

function workChance(at: number): number {
  const date = new Date(at);
  const weekend = date.getDay() % 6 === 0;
  const hour = date.getHours();
  if (hour >= 1 && hour < 9) return 0;
  return weekend ? 0.3 : 0.65;
}

function generator(seed: number): () => number {
  let state = seed * 7919;
  return () => {
    state = (state * 16807) % 2147483647;
    return state / 2147483647;
  };
}

function iso(time: number): string {
  return `${new Date(time).toISOString().slice(0, 19)}Z`;
}
