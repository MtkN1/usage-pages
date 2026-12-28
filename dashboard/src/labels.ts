const CHARACTER_WIDTH = 7;
const HEIGHT = 16;
/** From the marked point to the baseline of a label below or above it. */
const BELOW = 18;
const ABOVE = -9;
const SIDE = 7;

export interface Position {
  x: number;
  y: number;
}

export interface Label extends Position {
  text: string;
  anchor: "start" | "end";
}

interface Bounds {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

/**
 * Put a label next to each point, where it covers the least of the lines.
 *
 * Each point has its possible texts, best first. The first one with enough room is used.
 * Labels that would cover an earlier one are left out. The tooltip still has their values.
 */
export function placeLabels(
  points: (Position & { texts: string[] })[],
  lines: Position[][],
  plot: Bounds,
): Label[] {
  const path = lines.flatMap(fill);
  const placed: Label[] = [];
  for (const { texts, x, y } of points) {
    const options = texts.map((text) =>
      [
        { text, x: x - SIDE, y: y + BELOW, anchor: "end" as const },
        { text, x: x + SIDE, y: y + BELOW, anchor: "start" as const },
        { text, x: x - SIDE, y: y + ABOVE, anchor: "end" as const },
        { text, x: x + SIDE, y: y + ABOVE, anchor: "start" as const },
      ].filter((label) => {
        const box = bounds(label);
        const isInside =
          box.left >= plot.left &&
          box.right <= plot.right &&
          box.top >= plot.top &&
          box.bottom <= plot.bottom;
        return isInside && !placed.some((other) => overlap(box, bounds(other)));
      }),
    );
    const free = options.find((labels) => labels.length > 0) ?? [];
    const covered = free.map(
      (label) => path.filter((point) => contains(bounds(label), point)).length,
    );
    const best = free[covered.indexOf(Math.min(...covered))];
    if (best) placed.push(best);
  }
  return placed;
}

/** The points of a line, close enough together that none can pass through a label unseen. */
function fill(line: Position[]): Position[] {
  return line.flatMap((end, i) => {
    const start = line[i - 1] ?? end;
    const count =
      Math.ceil(Math.max(Math.abs(end.x - start.x), Math.abs(end.y - start.y)) / 4) || 1;
    return Array.from({ length: count }, (_, n) => ({
      x: end.x - ((end.x - start.x) * n) / count,
      y: end.y - ((end.y - start.y) * n) / count,
    }));
  });
}

function bounds({ text, x, y, anchor }: Label): Bounds {
  const width = text.length * CHARACTER_WIDTH;
  const left = anchor === "end" ? x - width : x;
  return { left, right: left + width, top: y - HEIGHT + 3, bottom: y + 3 };
}

function contains({ left, right, top, bottom }: Bounds, { x, y }: Position): boolean {
  return x >= left && x <= right && y >= top && y <= bottom;
}

function overlap(a: Bounds, b: Bounds): boolean {
  return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
}
