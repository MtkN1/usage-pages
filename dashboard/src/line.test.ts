import assert from "node:assert/strict";
import { test } from "node:test";
import { dailyLows, findGaps, leftNow, longestStep, traceLimit } from "./line.ts";

const START = new Date(2026, 11, 26).getTime();
const at = (minutes: number) => START + minutes * 60_000;
const iso = (minutes: number) => new Date(at(minutes)).toISOString();

type Reading = [minutes: number, used: number, resets: number | null];
const samples = (...readings: Reading[]) =>
  readings.map(([minutes, used, resets]) => ({
    provider: "claude",
    at: iso(minutes),
    windows: [
      {
        id: "session",
        scope: null,
        duration_minutes: 300,
        used_percent: used,
        resets_at: resets === null ? null : iso(resets),
      },
    ],
  }));
const trace = (...readings: Reading[]) =>
  traceLimit(samples(...readings), "session/null", 90 * 60_000);

const HOURS = 60;

test("a reset ends one stroke and starts the next at 100%", () => {
  const { strokes, windows } = trace([0, 40, 20], [15, 60, 20], [30, 5, 5 * HOURS + 20]);
  assert.deepEqual(strokes, [
    [
      { at: at(0), left: 60 },
      { at: at(15), left: 40 },
      { at: at(20), left: 40 },
    ],
    [
      { at: at(20), left: 100 },
      { at: at(30), left: 95 },
    ],
  ]);
  assert.deepEqual(windows, [
    { start: at(20 - 5 * HOURS), end: at(20), early: false, leftAtEnd: 40 },
    { start: at(20), end: at(20 + 5 * HOURS), early: false },
  ]);
});

test("a window that the service resets early ends at the reading that shows it", () => {
  const { strokes, windows } = trace([0, 40, 200], [15, 0, 15 + 5 * HOURS]);
  assert.deepEqual(windows, [{ start: at(-100), end: at(15), early: true, leftAtEnd: 60 }]);
  assert.deepEqual(strokes[1], [{ at: at(15), left: 100 }]);
});

test("an early reset is found even if nothing was used", () => {
  const { windows } = trace([0, 0, 200], [15, 0, 15 + 5 * HOURS]);
  assert.deepEqual(
    windows.map((window) => [window.end, window.early]),
    [[at(15), true]],
  );
});

test("an early reset is placed where the next window starts", () => {
  const { windows } = trace([0, 40, 200], [15, 2, 10 + 5 * HOURS]);
  assert.deepEqual(
    windows.map((window) => window.start),
    [at(-100), at(10)],
  );
  assert.equal(windows[0]!.end, at(10));
});

test("an unused limit has no window, though its reset keeps moving", () => {
  const { strokes, windows } = trace(
    [0, 0, 5 * HOURS],
    [15, 0, 15 + 5 * HOURS],
    [30, 0, null],
    [45, 4, 40 + 5 * HOURS],
  );
  assert.equal(strokes.length, 1);
  assert.deepEqual(windows, [{ start: at(40), end: at(40 + 5 * HOURS), early: false }]);
});

test("a corrected reset time does not end the window", () => {
  const { strokes, windows } = trace([0, 40, 200], [15, 41, 200.05], [30, 41, 230]);
  assert.equal(strokes.length, 1);
  assert.equal(windows.length, 1);
  assert.equal(windows[0]!.end, at(230));
});

test("missing readings break the line, and only what was read is claimed", () => {
  const { strokes, windows } = trace([0, 40, 60], [200, 10, 400]);
  assert.equal(strokes.length, 2);
  assert.deepEqual(windows, [
    { start: at(60 - 5 * HOURS), end: at(60), early: false },
    { start: at(100), end: at(400), early: false },
  ]);
});

test("a window continues through missing readings", () => {
  const { strokes, windows } = trace([0, 10, 290], [200, 40, 290]);
  assert.equal(strokes.length, 2);
  assert.equal(windows.length, 1);
});

test("gaps include the time before the first and after the last reading", () => {
  const readings = samples([200, 1, null], [215, 1, null], [230, 1, null]);
  const step = longestStep(readings);
  assert.deepEqual(findGaps(readings, step, at(0), at(240)), [[at(0), at(200)]]);
  assert.deepEqual(findGaps([], step, at(0), at(240)), [[at(0), at(240)]]);
});

test("rarer updates allow longer steps", () => {
  assert.equal(longestStep(samples([0, 1, null], [60, 1, null], [120, 1, null])), 180 * 60_000);
});

test("daily lows break at a day without readings", () => {
  const day = 24 * 60;
  const line = trace([60, 10, null], [75, 30, null], [day + 60, 20, null], [3 * day + 60, 5, null]);
  assert.deepEqual(
    dailyLows(line).strokes.map((stroke) => stroke.map((point) => point.left)),
    [[70, 80], [95]],
  );
});

test("what is left is known from the last reading until the reset", () => {
  const left = (used: number, resets: number | null, now: number) =>
    leftNow(samples([0, used, resets])[0]!.windows[0]!, at(0), at(now));
  assert.equal(left(40, 60, 59), 60);
  assert.equal(left(100, 60, 59), 0);
  assert.equal(left(100, 60, 60), undefined);
  // An unused limit only starts when it is used, so nothing has reset.
  assert.equal(left(0, 5 * HOURS, 6 * HOURS), 100);
  assert.equal(left(0, null, 60), 100);
});

test("a limit is reached once in each window, at the first reading that shows it", () => {
  const next = 60 + 5 * HOURS;
  const line = trace(
    [0, 99.7, 60],
    [15, 100, 60],
    [30, 100, 60],
    [70, 50, next],
    [85, 100, next],
    // The limit was reset and used up again while there were no readings.
    [next + 60, 100, next + 5 * HOURS],
  );
  assert.deepEqual(line.reached, [at(15), at(85), at(next + 60)]);
  assert.deepEqual(dailyLows(line).reached, [at(15)]);
});
