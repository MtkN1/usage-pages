import assert from "node:assert/strict";
import { test } from "node:test";
import { arrangeLimits, limitLabel } from "./limit.ts";

const limit = (id: string, duration_minutes: number | null, scope: string | null = null) => ({
  id,
  scope,
  duration_minutes,
  used_percent: 0,
  resets_at: null,
});
const arrange = (...limits: ReturnType<typeof limit>[]) =>
  arrangeLimits(limits).map((shown) => [limitLabel(shown), shown.series]);

const WEEK = 7 * 24 * 60;

test("the shortest limit is first, and limits of the same length keep their order", () => {
  const expected = [
    ["5-hour", 2],
    ["Weekly", 1],
    ["Weekly · Opus", 3],
    ["Weekly · Sonnet", 4],
  ];
  const session = limit("session", 300);
  const weekly = limit("weekly_all", WEEK);
  const opus = limit("weekly_scoped", WEEK, "Opus");
  const sonnet = limit("weekly_scoped", WEEK, "Sonnet");
  assert.deepEqual(arrange(session, weekly, opus, sonnet), expected);
  // The limit of the whole plan is before those of one model, however the service lists them.
  assert.deepEqual(arrange(opus, sonnet, weekly, session), expected);
});

test("a limit of unknown length is last", () => {
  assert.deepEqual(arrange(limit("credits", null), limit("primary", 300)), [
    ["5-hour", 2],
    ["Credits", 1],
  ]);
});
