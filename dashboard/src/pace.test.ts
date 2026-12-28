import assert from "node:assert/strict";
import { test } from "node:test";
import { findPace } from "./pace.ts";

const HOUR = 60 * 60_000;
const START = Date.UTC(2026, 11, 28);

/** A 5-hour window, read some hours after it started. */
const pace = (hours: number, used: number, now = hours, limit = {}) =>
  findPace(
    {
      id: "session",
      scope: null,
      duration_minutes: 300,
      used_percent: used,
      resets_at: new Date(START + 5 * HOUR).toISOString(),
      ...limit,
    },
    START + hours * HOUR,
    START + now * HOUR,
  );

test("time left follows the clock, the forecast follows the reading", () => {
  assert.deepEqual(pace(2, 20, 3), { timeLeft: 40, forecast: { kind: "over", left: 50 } });
});

test("a limit used faster than time passes runs out before the reset", () => {
  assert.deepEqual(pace(2, 80)?.forecast, { kind: "short", early: 2.5 * HOUR });
});

test("ending close to zero or to the reset counts as using it all", () => {
  assert.deepEqual(pace(2.5, 46)?.forecast, { kind: "even" });
  assert.deepEqual(pace(2.5, 50)?.forecast, { kind: "even" });
  assert.deepEqual(pace(2.5, 52)?.forecast, { kind: "even" });
});

test("a window that has just started has no forecast", () => {
  assert.deepEqual(pace(0.5, 12), { timeLeft: 90, forecast: undefined });
});

test("heavy use right after the start is forecast", () => {
  assert.deepEqual(pace(0.5, 40)?.forecast, { kind: "short", early: 3.75 * HOUR });
});

test("a reading from before the start of the window still gives a forecast", () => {
  assert.deepEqual(pace(-0.01, 20)?.forecast, { kind: "short", early: 5 * HOUR });
});

test("there is no pace without a running window", () => {
  assert.equal(pace(4, 50, 5), undefined);
  assert.equal(pace(0, 0), undefined);
  assert.equal(pace(2, 0, 2, { resets_at: null }), undefined);
  assert.equal(pace(2, 50, 2, { duration_minutes: null }), undefined);
});
