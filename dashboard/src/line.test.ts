import assert from "node:assert/strict";
import { test } from "node:test";
import { dailyHighs, findGaps, longestStep, traceLimit } from "./line.ts";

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
const trace = (...readings: Reading[]) => traceLimit(samples(...readings), "session/null", 90 * 60_000);

test("a reset ends one stroke and starts the next at zero", () => {
  const { strokes, resets } = trace([0, 40, 20], [15, 60, 20], [30, 5, 320]);
  assert.deepEqual(resets, [{ at: at(20), used: 60 }]);
  assert.deepEqual(strokes, [
    [{ at: at(0), used: 40 }, { at: at(15), used: 60 }, { at: at(20), used: 60 }],
    [{ at: at(20), used: 0 }, { at: at(30), used: 5 }],
  ]);
});

test("a reset ahead of time is placed at the reading that shows it", () => {
  const { resets } = trace([0, 40, 200], [15, 0, 315]);
  assert.deepEqual(resets, [{ at: at(15), used: 40 }]);
});

test("an unused limit whose reset keeps moving is one line", () => {
  assert.equal(trace([0, 0, 300], [15, 0, 315], [30, 4, 330]).strokes.length, 1);
});

test("reset times a few seconds apart are the same reset", () => {
  assert.equal(trace([0, 40, 200], [15, 39, 200.05]).resets.length, 0);
});

test("missing readings break the line without claiming a reset", () => {
  const { strokes, resets } = trace([0, 40, 60], [200, 10, 400]);
  assert.equal(strokes.length, 2);
  assert.deepEqual(resets, []);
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

test("daily highs break at a day without readings", () => {
  const day = 24 * 60;
  const line = trace([60, 10, null], [75, 30, null], [day + 60, 20, null], [3 * day + 60, 5, null]);
  assert.deepEqual(
    dailyHighs(line).strokes.map((stroke) => stroke.map((point) => point.used)),
    [[30, 20], [5]],
  );
});
