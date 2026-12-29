import { type KeyboardEvent, type PointerEvent, useLayoutEffect, useRef, useState } from "react";
import type { Sample } from "./history";
import { placeLabels } from "./labels";
import { isShort, limitLabel, type ShownLimit, shortPeriod } from "./limit";
import {
  dailyLows,
  findGaps,
  type Line,
  limitKey,
  longestStep,
  startOfDay,
  type LimitWindow,
  type Point,
  traceLimit,
} from "./line";
import { formatDateTime, HOUR, timeTicks } from "./time";

const PLOT_HEIGHT = 240;
const MARGIN = { top: 12, right: 16, left: 44 };
const AXIS_HEIGHT = 28;
/** Below the axis, one row for each limit shows its windows. */
const ROW_HEIGHT = 14;
const BAR_HEIGHT = 8;
const WINDOW_SPACE = 2;
const PERCENT_TICKS = [0, 25, 50, 75, 100];
const NARROWEST_GAP_LABEL = 90;
/** Short limits reset several times a day, so a month of them is only a blur. */
const DAILY_LOWS_FROM_DAYS = 30;

interface Props {
  name: string;
  /** Shortest first. */
  limits: ShownLimit[];
  samples: Sample[];
  days: number;
  now: number;
}

/** Usage over time. The right edge is always now. */
export function Timeline({ name, limits, samples, days, now }: Props) {
  const [ref, width] = useWidth();
  const [selected, setSelected] = useState<number>();

  const from = now - days * 24 * HOUR;
  const left = MARGIN.left;
  const right = Math.max(left + 1, width - MARGIN.right);
  const bottom = MARGIN.top + PLOT_HEIGHT;
  const rows = bottom + AXIS_HEIGHT;
  const height = rows + limits.length * ROW_HEIGHT;
  const x = (at: number) => left + ((at - from) / (now - from)) * (right - left);
  const y = (percent: number) => bottom - (Math.max(0, Math.min(percent, 100)) / 100) * PLOT_HEIGHT;

  const step = longestStep(samples);
  const lines = limits.map((limit) => {
    const line = traceLimit(samples, limitKey(limit), step);
    const short = isShort(limit);
    const daily = short && days >= DAILY_LOWS_FROM_DAYS;
    return { limit, short, daily, line: daily ? dailyLows(line) : line };
  });
  // Mark the resets of the limits that have room for it. The bars show those of every limit.
  const resets = lines.flatMap(({ limit, short, line }, row) =>
    (short ? days === 1 : limit.scope === null)
      ? line.windows
          .filter(({ end }) => end >= from && end <= now)
          .map((window) => ({ row, series: limit.series, short, ...window }))
      : [],
  );
  // Where there is no room for every label, those of the longest limits come first.
  const longestFirst = resets.toSorted((a, b) => b.row - a.row);
  const used = longestFirst.flatMap(({ series, end, leftAtEnd, early }) => {
    if (leftAtEnd === undefined || leftAtEnd > 99) return [];
    const text = `${Math.round(leftAtEnd)}% left`;
    const texts = early ? [`${text} · early reset`, text] : [text];
    return [{ series, x: x(end), y: y(leftAtEnd), texts }];
  });
  const reached = lines
    .toReversed()
    .flatMap(({ limit, line }) =>
      line.reached
        .filter((at) => at >= from && at <= now)
        .map((at) => ({
          series: limit.series,
          x: x(at),
          y: y(0),
          texts: [`${limitLabel(limit)} limit reached`, "Limit reached"],
        })),
    );
  const labels = placeLabels(
    [...reached, ...used],
    [
      ...lines.flatMap(({ line }) =>
        line.strokes.map((points) => points.map(({ at, left }) => ({ x: x(at), y: y(left) }))),
      ),
      ...resets.map(({ end }) => [
        { x: x(end), y: y(100) },
        { x: x(end), y: y(0) },
      ]),
    ],
    { left, right, top: 0, bottom },
  );
  const ticks = timeTicks(from, now, days, right - left);
  const visible = samples.filter((sample) => {
    const at = Date.parse(sample.at);
    return at >= from && at <= now;
  });
  const sample = visible.find((s) => Date.parse(s.at) === selected);
  const values = lines.map(({ limit, daily, line }): Point | undefined => {
    if (selected === undefined || !sample) return undefined;
    if (daily) {
      return line.strokes.flat().find((p) => startOfDay(p.at) === startOfDay(selected));
    }
    const reading = sample.windows.find((w) => limitKey(w) === limitKey(limit));
    return reading && { at: selected, left: 100 - reading.used_percent };
  });

  function select(event: PointerEvent<SVGSVGElement>) {
    const pointer = event.clientX - event.currentTarget.getBoundingClientRect().left;
    const nearest = visible.reduce<number | undefined>((best, { at }) => {
      const time = Date.parse(at);
      const isNearer =
        best === undefined || Math.abs(x(time) - pointer) < Math.abs(x(best) - pointer);
      return isNearer ? time : best;
    }, undefined);
    // Do not show a reading for a place that has none.
    const limit = Math.max(12, x(from + step / 2) - left);
    setSelected(
      nearest !== undefined && Math.abs(x(nearest) - pointer) <= limit ? nearest : undefined,
    );
  }

  function move(event: KeyboardEvent) {
    const direction = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!direction || visible.length === 0) return;
    event.preventDefault();
    const current = visible.findIndex((s) => Date.parse(s.at) === selected);
    const next = current < 0 ? visible.length - 1 : current + direction;
    setSelected(Date.parse(visible[Math.max(0, Math.min(next, visible.length - 1))]!.at));
  }

  return (
    <div className="timeline" ref={ref}>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={`What was left of the ${name} limits over the last ${days === 1 ? "24 hours" : `${days} days`}. Use the arrow keys to read values.`}
        tabIndex={0}
        onPointerMove={select}
        onPointerDown={select}
        onPointerLeave={() => setSelected(undefined)}
        onKeyDown={move}
        onBlur={() => setSelected(undefined)}
      >
        <clipPath id={`plot-${name}`}>
          <rect x={left} y={0} width={right - left} height={height} />
        </clipPath>
        {PERCENT_TICKS.map((percent) => (
          <g key={percent}>
            <line className="grid" x1={left} x2={right} y1={y(percent)} y2={y(percent)} />
            <text x={left - 8} y={y(percent)} dy="0.32em" textAnchor="end">
              {percent}%
            </text>
          </g>
        ))}
        {ticks.map(({ at }) => (
          <line key={at} className="grid" x1={x(at)} x2={x(at)} y1={MARGIN.top} y2={bottom} />
        ))}
        {/* From the top of the chart down to the end of the window's bar. */}
        {resets.map(({ row, series, short, end }) => (
          <line
            key={`${series}/${end}`}
            className={`reset series-${series}${short ? " quiet" : ""}`}
            x1={x(end)}
            x2={x(end)}
            y1={y(100)}
            y2={rows + row * ROW_HEIGHT + BAR_HEIGHT}
          />
        ))}
        {ticks.map(({ at, label }) => (
          <text key={at} x={x(at)} y={bottom + 20} textAnchor="middle">
            {label}
          </text>
        ))}
        {findGaps(samples, step, from, now).map(([start, end]) => (
          <g key={start}>
            <rect
              className="gap"
              x={x(start)}
              y={MARGIN.top}
              width={x(end) - x(start)}
              height={bottom - MARGIN.top}
            />
            {x(end) - x(start) >= NARROWEST_GAP_LABEL && (
              <text
                className="gap-label"
                x={(x(start) + x(end)) / 2}
                y={bottom - 10}
                textAnchor="middle"
              >
                No readings
              </text>
            )}
          </g>
        ))}
        <g clipPath={`url(#plot-${CSS.escape(name)})`}>
          {/* The longest limits are drawn last, on top: they have fewer windows and matter more. */}
          {lines.map(({ limit, short, line }) => (
            <Stroke
              key={limitKey(limit)}
              className={`series-${limit.series}${short && days > 1 ? " quiet" : ""}`}
              line={line}
              x={x}
              y={y}
            />
          ))}
        </g>
        {used.map((point) => (
          <circle
            key={`${point.series}/${point.x}`}
            className={`series-${point.series}`}
            cx={point.x}
            cy={point.y}
            r={4}
          />
        ))}
        {reached.map((point) => (
          <path
            key={`${point.series}/${point.x}`}
            className="reached"
            d={`M${point.x} ${point.y - 6}l6 10h-12z`}
          />
        ))}
        {labels.map((label) => (
          <text
            key={`${label.x}/${label.y}`}
            className="value"
            x={label.x}
            y={label.y}
            textAnchor={label.anchor}
          >
            {label.text}
          </text>
        ))}
        {lines.map(({ limit, line }, row) => (
          <g key={limitKey(limit)} className={`series-${limit.series}`}>
            <text
              className="row-label"
              x={left - 8}
              y={rows + row * ROW_HEIGHT + BAR_HEIGHT / 2}
              dy="0.32em"
              textAnchor="end"
            >
              {shortPeriod(limit)}
            </text>
            {line.windows
              .filter(({ start, end }) => end > from && start < now)
              .map((window) => (
                <WindowBar
                  key={window.start}
                  window={window}
                  x={x}
                  y={rows + row * ROW_HEIGHT}
                  from={from}
                  now={now}
                />
              ))}
          </g>
        ))}
        {selected !== undefined && sample && (
          <g>
            <line
              className="crosshair"
              x1={x(selected)}
              x2={x(selected)}
              y1={MARGIN.top}
              y2={bottom}
            />
            {values.map(
              (point, index) =>
                point && (
                  <circle
                    key={index}
                    className={`series-${limits[index]!.series}`}
                    cx={x(point.at)}
                    cy={y(point.left)}
                    r={4}
                  />
                ),
            )}
          </g>
        )}
      </svg>
      {selected !== undefined && sample && (
        <div
          className="tooltip"
          role="status"
          style={
            x(selected) > width / 2
              ? { right: width - x(selected) + 12 }
              : { left: x(selected) + 12 }
          }
        >
          <div className="muted">{formatDateTime(sample.at)}</div>
          {lines.map(({ limit, daily }, index) => {
            const point = values[index];
            return (
              point && (
                <div key={limitKey(limit)}>
                  <Key series={limit.series} /> <strong>{Math.round(point.left)}%</strong>{" "}
                  <span className="muted">
                    {limitLabel(limit)}
                    {daily && ", lowest that day"}
                  </span>
                </div>
              )
            );
          })}
        </div>
      )}
    </div>
  );
}

/** One window. Its end is cut off at the right edge while it is still running. */
function WindowBar(props: {
  window: LimitWindow;
  x: (at: number) => number;
  y: number;
  from: number;
  now: number;
}) {
  const { window, x, y, from, now } = props;
  const begin = x(Math.max(window.start, from));
  const width = x(Math.min(window.end, now)) - begin - (window.end <= now ? WINDOW_SPACE : 0);
  return (
    <rect
      className="window-bar"
      x={begin}
      y={y}
      width={Math.max(1, width)}
      height={BAR_HEIGHT}
      rx={2}
    >
      <title>
        {`${formatDateTime(window.start)} – ${formatDateTime(window.end)}${window.early ? " (reset early)" : ""}`}
      </title>
    </rect>
  );
}

/** The sample of a line's color that names it. */
export function Key({ series }: { series: number }) {
  return (
    <svg className={`key series-${series}`} viewBox="0 0 16 4" aria-hidden="true">
      <path d="M1 2H15" />
    </svg>
  );
}

function Stroke({
  className,
  line,
  x,
  y,
}: {
  className: string;
  line: Line;
  x: (at: number) => number;
  y: (percent: number) => number;
}) {
  const move = ({ at, left }: Point) => `${x(at).toFixed(1)} ${y(left).toFixed(1)}`;
  const path = line.strokes.map((points) => `M${points.map(move).join("L")}`).join("");
  return (
    <g className={className}>
      <path className="stroke" d={path} />
      {line.strokes
        .filter((points) => points.length === 1)
        .map(([point]) => (
          <circle key={point!.at} cx={x(point!.at)} cy={y(point!.left)} r={2.5} />
        ))}
    </g>
  );
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const element = ref.current!;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    setWidth(element.clientWidth);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}
