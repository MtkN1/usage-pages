import { type KeyboardEvent, type PointerEvent, useLayoutEffect, useRef, useState } from "react";
import type { Sample } from "./history";
import { limitLabel } from "./limit";
import {
  dailyHighs,
  findGaps,
  type Line,
  limitKey,
  longestStep,
  startOfDay,
  type Point,
  traceLimit,
} from "./line";
import { formatDateTime, HOUR, timeTicks } from "./time";
import type { Window } from "./usage";

const HEIGHT = 280;
const MARGIN = { top: 24, right: 16, bottom: 28, left: 44 };
const PERCENT_TICKS = [0, 25, 50, 75, 100];
const NARROWEST_GAP_LABEL = 90;
/** Short limits reset several times a day, so a month of them is only a blur. */
const DAILY_HIGHS_FROM_DAYS = 30;

interface Props {
  name: string;
  windows: Window[];
  samples: Sample[];
  days: number;
  now: number;
}

/** Usage over time. The right edge is always now. */
export function Timeline({ name, windows, samples, days, now }: Props) {
  const [ref, width] = useWidth();
  const [selected, setSelected] = useState<number>();

  const from = now - days * 24 * HOUR;
  const left = MARGIN.left;
  const right = Math.max(left + 1, width - MARGIN.right);
  const bottom = HEIGHT - MARGIN.bottom;
  const x = (at: number) => left + ((at - from) / (now - from)) * (right - left);
  const y = (used: number) =>
    bottom - (Math.min(used, 100) / 100) * (bottom - MARGIN.top);

  const step = longestStep(samples);
  const lines = windows.map((window) => {
    const line = traceLimit(samples, limitKey(window), step);
    const short = isShort(window);
    const daily = short && days >= DAILY_HIGHS_FROM_DAYS;
    return { window, short, daily, line: daily ? dailyHighs(line) : line };
  });
  const visible = samples.filter((sample) => {
    const at = Date.parse(sample.at);
    return at >= from && at <= now;
  });
  const sample = visible.find((s) => Date.parse(s.at) === selected);
  const values = lines.map(({ window, daily, line }): Point | undefined => {
    if (selected === undefined || !sample) return undefined;
    if (daily) {
      return line.strokes.flat().find((p) => startOfDay(p.at) === startOfDay(selected));
    }
    const reading = sample.windows.find((w) => limitKey(w) === limitKey(window));
    return reading && { at: selected, used: reading.used_percent };
  });

  function select(event: PointerEvent<SVGSVGElement>) {
    const pointer = event.clientX - event.currentTarget.getBoundingClientRect().left;
    const nearest = visible.reduce<number | undefined>((best, { at }) => {
      const time = Date.parse(at);
      const isNearer = best === undefined || Math.abs(x(time) - pointer) < Math.abs(x(best) - pointer);
      return isNearer ? time : best;
    }, undefined);
    // Do not show a reading for a place that has none.
    const limit = Math.max(12, x(from + step / 2) - left);
    setSelected(nearest !== undefined && Math.abs(x(nearest) - pointer) <= limit ? nearest : undefined);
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
        height={HEIGHT}
        role="img"
        aria-label={`${name} usage over the last ${days === 1 ? "24 hours" : `${days} days`}. Use the arrow keys to read values.`}
        tabIndex={0}
        onPointerMove={select}
        onPointerDown={select}
        onPointerLeave={() => setSelected(undefined)}
        onKeyDown={move}
        onBlur={() => setSelected(undefined)}
      >
        <clipPath id={`plot-${name}`}>
          <rect x={left} y={0} width={right - left} height={HEIGHT} />
        </clipPath>
        {PERCENT_TICKS.map((percent) => (
          <g key={percent}>
            <line className="grid" x1={left} x2={right} y1={y(percent)} y2={y(percent)} />
            <text x={left - 8} y={y(percent)} dy="0.32em" textAnchor="end">
              {percent}%
            </text>
          </g>
        ))}
        {timeTicks(from, now, days, right - left).map(({ at, label }) => (
          <g key={at}>
            <line className="grid" x1={x(at)} x2={x(at)} y1={MARGIN.top} y2={bottom} />
            <text x={x(at)} y={HEIGHT - 8} textAnchor="middle">
              {label}
            </text>
          </g>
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
              <text x={(x(start) + x(end)) / 2} y={bottom - 10} textAnchor="middle">
                No readings
              </text>
            )}
          </g>
        ))}
        <g clipPath={`url(#plot-${CSS.escape(name)})`}>
          {/* The long limits go on top: there are fewer of them and they matter more. */}
          {[...lines.keys()]
            .sort((a, b) => Number(lines[b]!.short) - Number(lines[a]!.short))
            .map((index) => {
              const { window, short, line } = lines[index]!;
              return (
                <Stroke
                  key={limitKey(window)}
                  className={`series-${index + 1}${short && days > 1 ? " quiet" : ""}`}
                  line={line}
                  x={x}
                  y={y}
                />
              );
            })}
        </g>
        {lines.map(({ window, short, line }, index) =>
          // One label for each reset, of the limits that have room for it.
          (short ? days === 1 : window.scope === null) &&
          line.resets
            .filter(({ at, used }) => at >= from && used >= 1)
            .map((point) => (
              <g key={`${index}/${point.at}`} className={`series-${index + 1}`}>
                <circle cx={x(point.at)} cy={y(point.used)} r={4} />
                <text
                  className="value"
                  x={Math.max(x(point.at), left + 18)}
                  y={y(point.used) - 9}
                  textAnchor="middle"
                >
                  {Math.round(point.used)}%
                </text>
              </g>
            )),
        )}
        {selected !== undefined && sample && (
          <g>
            <line className="crosshair" x1={x(selected)} x2={x(selected)} y1={MARGIN.top} y2={bottom} />
            {values.map(
              (point, index) =>
                point && (
                  <circle
                    key={index}
                    className={`series-${index + 1}`}
                    cx={x(point.at)}
                    cy={y(point.used)}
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
          style={x(selected) > width / 2 ? { right: width - x(selected) + 12 } : { left: x(selected) + 12 }}
        >
          <div className="muted">{formatDateTime(sample.at)}</div>
          {lines.map(({ window, daily }, index) => {
            const point = values[index];
            return (
              point && (
                <div key={limitKey(window)}>
                  <Key index={index} /> <strong>{Math.round(point.used)}%</strong>{" "}
                  <span className="muted">
                    {limitLabel(window)}
                    {daily && ", highest that day"}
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

/** The sample of a line's color that names it. */
export function Key({ index }: { index: number }) {
  return (
    <svg className={`key series-${index + 1}`} viewBox="0 0 16 4" aria-hidden="true">
      <path d="M1 2H15" />
    </svg>
  );
}

export function isShort(window: Window): boolean {
  return window.duration_minutes !== null && window.duration_minutes < 24 * 60;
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
  y: (used: number) => number;
}) {
  const move = ({ at, used }: Point) => `${x(at).toFixed(1)} ${y(used).toFixed(1)}`;
  const path = line.strokes.map((points) => `M${points.map(move).join("L")}`).join("");
  return (
    <g className={className}>
      <path className="stroke" d={path} />
      {line.resets.map(({ at, used }) => (
        <line key={at} className="reset" x1={x(at)} x2={x(at)} y1={y(used)} y2={y(0)} />
      ))}
      {line.strokes
        .filter((points) => points.length === 1)
        .map(([point]) => (
          <circle key={point!.at} cx={x(point!.at)} cy={y(point!.used)} r={2.5} />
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
