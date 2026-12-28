import assert from "node:assert/strict";
import { test } from "node:test";
import { placeLabels } from "./labels.ts";

const plot = { left: 0, right: 400, top: 0, bottom: 200 };
const place = (points: [number, number][], ...lines: [number, number][][]) =>
  placeLabels(
    points.map(([x, y]) => ({ x, y, texts: ["54% left"] })),
    lines.map((line) => line.map(([x, y]) => ({ x, y }))),
    plot,
  ).map((label) => [label.anchor, label.y]);

test("a label is below its point, to the left", () => {
  assert.deepEqual(place([[200, 100]]), [["end", 118]]);
});

test("a label moves away from a line that passes below", () => {
  assert.deepEqual(
    place(
      [[200, 100]],
      [
        [0, 112],
        [400, 112],
      ],
    ),
    [["end", 91]],
  );
});

test("a label stays inside the plot", () => {
  assert.deepEqual(place([[10, 195]]), [["start", 186]]);
});

test("a second label moves away from the first, or is left out", () => {
  assert.deepEqual(
    place([
      [200, 100],
      [200, 104],
    ]),
    [
      ["end", 118],
      ["start", 122],
    ],
  );
  assert.equal(place(Array(6).fill([200, 100])).length, 4);
});

test("a shorter text is used where the best one does not fit", () => {
  const texts = ["54% left · early reset", "54% left"];
  const [label] = placeLabels([{ x: 100, y: 100, texts }], [], { ...plot, right: 200 });
  assert.equal(label?.text, "54% left");
});
