// Lightweight, dependency-free SVG charts for the Insights views.
//
// - <adlar-time-chart>: one value axis, line/step/area series over time, with shaded bands
//   (e.g. "calling for heat"); crosshair + tooltip on pointer and keyboard (arrow keys).
// - <adlar-bar-chart>: one series of daily columns.
// Both: <title>/<desc>, a "Show table" twin with every value, theme-aware colours (validated
// categorical slots, a light and a dark step), no animation, sized by their container.

import { LitElement, css, html, nothing, svg, type PropertyValues, type TemplateResult } from "lit";
import type { ChartPoint, DayValue, Interval } from "./recorder";
import { DAY_MS, HOUR_MS } from "./recorder";
import { sharedStyles } from "./styles";

/** Categorical slot (fixed order: 1 blue, 2 orange, 3 aqua); colour follows the entity. */
export type Slot = 1 | 2 | 3;

export interface ChartSeries {
  key: string;
  label: string;
  slot: Slot;
  points: ChartPoint[];
  /** Hold each value until the next one (setpoints, targets). */
  step?: boolean;
  /** Soft 10 % wash under the line down to the axis baseline. */
  area?: boolean;
}

export interface ChartBand {
  key: string;
  label: string;
  tone: "neutral" | "violet";
  intervals: Interval[];
}

export type Formatter = (v: number | null) => string;

const M = { top: 24, right: 12, bottom: 26, left: 44 };
const PLOT_H = 180;
const MAX_TABLE_ROWS = 60;

const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v));
const f1 = (n: number): string => (Math.round(n * 10) / 10).toString();

/** Round tick values: steps of 1, 2, 2.5 or 5 x 10^k. */
export const niceTicks = (min: number, max: number, count = 4): number[] => {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  if (max - min < 1e-9) {
    min -= 1;
    max += 1;
  }
  const raw = (max - min) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const norm = raw / mag;
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
  const lo = Math.floor(min / step + 1e-9) * step;
  const hi = Math.ceil(max / step - 1e-9) * step;
  const ticks: number[] = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Math.round(v / step) * step);
  return ticks;
};

const tickDigits = (ticks: number[]): number => {
  const step = ticks.length > 1 ? Math.abs(ticks[1]! - ticks[0]!) : 1;
  return step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
};

/** Index of the last point at or before t, or -1. */
const indexAt = (pts: ChartPoint[], t: number): number => {
  let lo = 0;
  let hi = pts.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (pts[mid]!.t <= t) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found;
};

/** The recorded value in force at t (states hold until the next change). */
export const valueAt = (pts: ChartPoint[], t: number): number | null => {
  const i = indexAt(pts, t);
  return i < 0 ? null : pts[i]!.v;
};

/** Keep at most ~2 points per bucket (min and max, in time order) for long, dense series. */
const downsample = (pts: ChartPoint[], buckets: number, start: number, end: number): ChartPoint[] => {
  if (pts.length <= buckets * 2) return pts;
  const out: ChartPoint[] = [];
  const width = (end - start) / buckets;
  let i = 0;
  for (let b = 0; b < buckets && i < pts.length; b++) {
    const limit = start + (b + 1) * width;
    let lo: ChartPoint | null = null;
    let hi: ChartPoint | null = null;
    while (i < pts.length && (pts[i]!.t < limit || b === buckets - 1)) {
      const p = pts[i]!;
      if (p.v === null) {
        // Keep gaps: flush what we have, then the gap itself.
        if (lo) out.push(...(hi && hi !== lo ? (lo.t < hi.t ? [lo, hi] : [hi, lo]) : [lo]));
        out.push(p);
        lo = hi = null;
      } else {
        if (!lo || p.v < lo.v!) lo = p;
        if (!hi || p.v > hi.v!) hi = p;
      }
      i++;
    }
    if (lo) out.push(...(hi && hi !== lo ? (lo.t < hi.t ? [lo, hi] : [hi, lo]) : [lo]));
  }
  return out;
};

/** X axis ticks on local clock boundaries (DST safe: wall-clock arithmetic). */
const timeTicks = (start: number, end: number, maxTicks: number): { ticks: number[]; step: number } => {
  const steps = [HOUR_MS, 2 * HOUR_MS, 3 * HOUR_MS, 6 * HOUR_MS, 12 * HOUR_MS, DAY_MS, 2 * DAY_MS, 7 * DAY_MS];
  const step = steps.find((s) => (end - start) / s <= maxTicks) ?? 7 * DAY_MS;
  const ticks: number[] = [];
  const d = new Date(start);
  if (step < DAY_MS) {
    const hours = step / HOUR_MS;
    d.setMinutes(0, 0, 0);
    while (d.getTime() < start || d.getHours() % hours !== 0) d.setHours(d.getHours() + 1);
    for (; d.getTime() <= end; d.setHours(d.getHours() + hours)) ticks.push(d.getTime());
  } else {
    d.setHours(0, 0, 0, 0);
    if (d.getTime() < start) d.setDate(d.getDate() + 1);
    for (; d.getTime() <= end; d.setDate(d.getDate() + step / DAY_MS)) ticks.push(d.getTime());
  }
  return { ticks, step };
};

/** Shared base: container width tracking, theme flag, table toggle. */
abstract class ChartBase extends LitElement {
  declare heading: string;
  declare description: string;
  declare locale: string;
  declare dark: boolean;
  declare loading: boolean;
  declare format: Formatter;
  /** Optional unit shown above the value axis. */
  declare unit: string;
  declare protected _width: number;
  declare protected _showTable: boolean;
  /** Hovered / keyboard-selected position (time for line charts, index for bar charts). */
  declare protected _cursor: number | null;
  declare protected _kbd: boolean;

  static override properties = {
    heading: {},
    description: {},
    locale: {},
    dark: { type: Boolean, reflect: true },
    loading: { type: Boolean },
    format: { attribute: false },
    unit: {},
    _width: { state: true },
    _showTable: { state: true },
    _cursor: { state: true },
    _kbd: { state: true },
  };

  private _ro: ResizeObserver | undefined;
  private _raf = 0;

  constructor() {
    super();
    this.heading = "";
    this.description = "";
    this.locale = "en";
    this.dark = false;
    this.loading = false;
    this.unit = "";
    this.format = (v) => (v === null ? "—" : String(v));
    this._width = 0;
    this._showTable = false;
    this._cursor = null;
    this._kbd = false;
  }

  override connectedCallback(): void {
    super.connectedCallback();
    this._ro = new ResizeObserver((entries) => {
      const w = Math.floor(entries[0]?.contentRect.width ?? 0);
      if (w <= 0 || Math.abs(w - this._width) < 2) return;
      // Re-render on the next frame, not inside the observer callback (avoids RO loop errors).
      cancelAnimationFrame(this._raf);
      this._raf = requestAnimationFrame(() => (this._width = w));
    });
    this._ro.observe(this);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    this._ro?.disconnect();
    this._ro = undefined;
    cancelAnimationFrame(this._raf);
  }

  protected get _w(): number {
    return Math.max(260, this._width || 600);
  }

  protected _dateFmt(opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
    try {
      return new Intl.DateTimeFormat(this.locale, opts);
    } catch {
      return new Intl.DateTimeFormat(undefined, opts);
    }
  }

  protected _num(v: number, digits: number): string {
    try {
      return new Intl.NumberFormat(this.locale, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      }).format(v);
    } catch {
      return v.toFixed(digits);
    }
  }

  /** Pointer x in SVG user units (the viewBox equals the rendered pixel size). */
  protected _svgX(e: PointerEvent): number {
    const el = e.currentTarget as Element;
    const rect = el.getBoundingClientRect();
    return rect.width ? ((e.clientX - rect.left) * this._w) / rect.width : 0;
  }

  protected abstract _hasData(): boolean;
  protected abstract _renderPlot(): TemplateResult;
  protected abstract _renderTable(): TemplateResult;
  protected abstract _renderLegend(): TemplateResult | typeof nothing;
  /** Text for the keyboard live region at the cursor. */
  protected abstract _cursorText(): string;

  protected _onKey(e: KeyboardEvent, move: (dir: -1 | 1 | "home" | "end") => void): void {
    const map: Record<string, -1 | 1 | "home" | "end"> = {
      ArrowLeft: -1,
      ArrowRight: 1,
      ArrowDown: -1,
      ArrowUp: 1,
      Home: "home",
      End: "end",
    };
    if (e.key === "Escape") {
      this._cursor = null;
      return;
    }
    const dir = map[e.key];
    if (dir === undefined) return;
    e.preventDefault();
    this._kbd = true;
    move(dir);
  }

  protected override render(): TemplateResult {
    const has = this._hasData();
    return html`<figure aria-busy=${this.loading ? "true" : "false"}>
      <figcaption>
        <div class="head">
          <h3 id="title">${this.heading}</h3>
          ${has
            ? html`<button
                class="btn small"
                type="button"
                aria-expanded=${this._showTable ? "true" : "false"}
                aria-controls="table"
                @click=${() => (this._showTable = !this._showTable)}
              >
                ${this._showTable ? "Hide table" : "Show table"}
              </button>`
            : nothing}
        </div>
        ${has ? this._renderLegend() : nothing}
      </figcaption>
      <div class="plot ${this.loading ? "loading" : ""}">
        ${has
          ? this._renderPlot()
          : html`<p class="empty muted">
              ${this.loading ? "Loading…" : "Nothing recorded for this period."}
            </p>`}
      </div>
      <p class="visually-hidden" aria-live="polite">${this._kbd ? this._cursorText() : ""}</p>
      <div id="table" class="table-wrap" role="region" tabindex="0" aria-labelledby="title" ?hidden=${!has || !this._showTable}>
        ${has && this._showTable ? this._renderTable() : nothing}
      </div>
    </figure>`;
  }

  static override styles = [
    sharedStyles,
    css`
      :host {
        display: block;
        min-inline-size: 0;
        /* Categorical slots, light surface (validated: all pairs pass CVD / normal-vision). */
        --c1: #2a78d6;
        --c2: #eb6834;
        --c3: #1baf7a;
        --c-violet: #6250d6;
        --grid: color-mix(in srgb, var(--_fg) 10%, transparent);
        --axis: color-mix(in srgb, var(--_fg) 28%, transparent);
      }
      :host([dark]) {
        --c1: #3987e5;
        --c2: #d95926;
        --c3: #199e70;
        --c-violet: #9085e9;
      }
      figure {
        margin: 0;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      h3 {
        font-size: 1rem;
      }
      .btn.small {
        min-block-size: 36px;
        padding-inline: 0.8em;
        font-size: 0.875rem;
      }
      .chart-legend {
        display: flex;
        flex-wrap: wrap;
        gap: 4px 16px;
        margin: 4px 0 0;
        padding: 0;
        list-style: none;
        font-size: 0.8125rem;
        color: var(--_fg2);
      }
      .chart-legend li {
        display: inline-flex;
        align-items: center;
        gap: 6px;
      }
      .key-line {
        inline-size: 14px;
        block-size: 2px;
        border-radius: 1px;
      }
      .key-rect {
        inline-size: 12px;
        block-size: 12px;
        border-radius: 3px;
      }
      .plot {
        position: relative;
        transition: opacity 150ms;
      }
      .plot.loading {
        opacity: 0.5;
      }
      svg.chart {
        display: block;
        inline-size: 100%;
        overflow: visible;
        touch-action: pan-y;
        font-family: inherit;
      }
      .empty {
        display: grid;
        place-items: center;
        min-block-size: ${PLOT_H + M.top + M.bottom}px;
        margin: 0;
        font-size: 0.875rem;
      }
      .grid line {
        stroke: var(--grid);
        stroke-width: 1;
        shape-rendering: crispEdges;
      }
      .axis-line {
        stroke: var(--axis);
        stroke-width: 1;
        shape-rendering: crispEdges;
      }
      .tick {
        fill: var(--_fg2);
        font-size: 11px;
        font-variant-numeric: tabular-nums;
      }
      .s1 { --c: var(--c1); }
      .s2 { --c: var(--c2); }
      .s3 { --c: var(--c3); }
      .line {
        fill: none;
        stroke: var(--c);
        stroke-width: 2;
        stroke-linejoin: round;
        stroke-linecap: round;
      }
      .area {
        fill: var(--c);
        opacity: 0.1;
      }
      .dot {
        fill: var(--c);
        stroke: var(--_card);
        stroke-width: 2;
      }
      .band-neutral {
        fill: color-mix(in srgb, var(--_fg) 9%, transparent);
      }
      .band-violet {
        fill: color-mix(in srgb, var(--c-violet) 18%, transparent);
      }
      .cross {
        stroke: var(--_fg2);
        stroke-width: 1;
        shape-rendering: crispEdges;
      }
      .bar {
        fill: var(--c1);
      }
      .bar.hover {
        fill: color-mix(in srgb, var(--c1) 75%, var(--_card));
      }
      .bar-label {
        fill: var(--_fg);
        font-size: 11px;
        font-variant-numeric: tabular-nums;
      }
      .tip {
        position: absolute;
        inset-block-start: 0;
        z-index: 1;
        pointer-events: none;
        min-inline-size: 9rem;
        max-inline-size: 15rem;
        padding: 8px 10px;
        border-radius: 8px;
        background: var(--_card);
        color: var(--_fg);
        border: 1px solid var(--_divider);
        box-shadow: 0 2px 8px rgb(0 0 0 / 0.18);
        font-size: 0.8125rem;
      }
      .tip p {
        margin: 0;
      }
      .tip .when {
        color: var(--_fg2);
        margin-block-end: 4px;
      }
      .tip .row {
        display: flex;
        align-items: center;
        gap: 6px;
      }
      .tip strong {
        font-variant-numeric: tabular-nums;
      }
      .tip .lbl {
        color: var(--_fg2);
      }
      .table-wrap {
        overflow: auto;
        max-block-size: 320px;
        border: 1px solid var(--_divider);
        border-radius: 8px;
      }
      .table-wrap[hidden] {
        display: none;
      }
      table {
        border-collapse: separate;
        border-spacing: 0;
        inline-size: 100%;
        font-size: 0.875rem;
        font-variant-numeric: tabular-nums;
      }
      caption {
        text-align: start;
        padding: 8px 10px;
        color: var(--_fg2);
      }
      thead th {
        position: sticky;
        inset-block-start: 0;
        background: var(--_card);
        z-index: 1;
      }
      th,
      td {
        text-align: end;
        padding: 6px 10px;
        border-block-end: 1px solid var(--_divider);
        white-space: nowrap;
      }
      th:first-child,
      td:first-child {
        text-align: start;
      }
      tbody th {
        font-weight: 400;
      }
    `,
  ];
}

export class AdlarTimeChart extends ChartBase {
  declare start: number;
  declare end: number;
  declare series: ChartSeries[];
  declare bands: ChartBand[];
  /** Force the value axis to include these (e.g. 0 and 100 for percentages). */
  declare domain: [number, number] | null;
  /** Draw a zero reference line (signed values such as an adjustment). */
  declare zeroLine: boolean;
  /** Spacing of the table rows (ms). */
  declare tableStep: number;

  static override properties = {
    ...ChartBase.properties,
    start: { attribute: false },
    end: { attribute: false },
    series: { attribute: false },
    bands: { attribute: false },
    domain: { attribute: false },
    zeroLine: { type: Boolean },
    tableStep: { attribute: false },
  };

  constructor() {
    super();
    this.start = Date.now() - DAY_MS;
    this.end = Date.now();
    this.series = [];
    this.bands = [];
    this.domain = null;
    this.zeroLine = false;
    this.tableStep = HOUR_MS;
  }

  protected override willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("start") || changed.has("end")) {
      if (this._cursor !== null) this._cursor = clamp(this._cursor, this.start, this.end);
    }
  }

  protected _hasData(): boolean {
    return this.series.some((s) => s.points.some((p) => p.v !== null));
  }

  private get _plotW(): number {
    return this._w - M.left - M.right;
  }

  private _x(t: number): number {
    return M.left + ((t - this.start) / (this.end - this.start || 1)) * this._plotW;
  }

  private _yDomain(): number[] {
    let lo = Infinity;
    let hi = -Infinity;
    for (const s of this.series) {
      for (const p of s.points) {
        if (p.v === null || p.t > this.end) continue;
        lo = Math.min(lo, p.v);
        hi = Math.max(hi, p.v);
      }
    }
    if (this.domain) {
      lo = Math.min(lo, this.domain[0]);
      hi = Math.max(hi, this.domain[1]);
    }
    if (this.zeroLine) {
      lo = Math.min(lo, 0);
      hi = Math.max(hi, 0);
    }
    if (!Number.isFinite(lo)) return [0, 1];
    return niceTicks(lo, hi, 4);
  }

  /** Vertices of each unbroken run, the last value held until the chart end. */
  private _runs(s: ChartSeries, y: (v: number) => number): [number, number][][] {
    const pts = downsample(s.points, Math.max(50, Math.floor(this._plotW)), this.start, this.end);
    const runs: [number, number][][] = [];
    let run: [number, number][] | null = null;
    let lastY = 0;
    for (const p of pts) {
      if (p.t > this.end) break;
      if (p.v === null) {
        if (run) run.push([this._x(p.t), lastY]);
        run = null;
        continue;
      }
      const px = this._x(p.t);
      const py = y(p.v);
      if (!run) {
        run = [[px, py]];
        runs.push(run);
      } else {
        if (s.step) run.push([px, lastY]);
        run.push([px, py]);
      }
      lastY = py;
    }
    if (run) run.push([this._x(this.end), lastY]);
    return runs;
  }

  protected _renderLegend(): TemplateResult | typeof nothing {
    if (this.series.length < 2 && !this.bands.length) return nothing;
    return html`<ul class="chart-legend" aria-label="Legend">
      ${this.series.map(
        (s) => html`<li class="s${s.slot}">
          <span class=${s.area ? "key-rect" : "key-line"} style="background: var(--c)"></span>${s.label}
        </li>`,
      )}
      ${this.bands.map(
        (b) => html`<li><span class="key-rect band-${b.tone}-bg"></span>${b.label}</li>`,
      )}
    </ul>`;
  }

  private _moveCursor(dir: -1 | 1 | "home" | "end"): void {
    const span = this.end - this.start;
    const stepMs = span / 48;
    if (dir === "home") this._cursor = this.start;
    else if (dir === "end") this._cursor = this.end;
    else this._cursor = clamp((this._cursor ?? this.end) + dir * stepMs, this.start, this.end);
  }

  private _when(t: number): string {
    const long = this.end - this.start > DAY_MS * 1.5;
    return this._dateFmt(
      long ? { weekday: "short", day: "numeric", hour: "2-digit", minute: "2-digit" } : { hour: "2-digit", minute: "2-digit" },
    ).format(t);
  }

  protected _cursorText(): string {
    if (this._cursor === null) return "";
    const t = this._cursor;
    const parts = this.series.map((s) => `${s.label} ${this.format(valueAt(s.points, t))}`);
    for (const b of this.bands) if (b.intervals.some(([a, z]) => t >= a && t < z)) parts.push(b.label);
    return `${this._when(t)}: ${parts.join(", ")}`;
  }

  private _renderTip(): TemplateResult | typeof nothing {
    if (this._cursor === null) return nothing;
    const t = this._cursor;
    const x = this._x(t);
    const pct = (x / this._w) * 100;
    const right = pct > 55;
    const active = this.bands.filter((b) => b.intervals.some(([a, z]) => t >= a && t < z));
    return html`<div
      class="tip"
      aria-hidden="true"
      style=${right
        ? `inset-inline-end: ${100 - pct + 2}%`
        : `inset-inline-start: ${pct + 2}%`}
    >
      <p class="when">${this._when(t)}</p>
      ${this.series.map(
        (s) => html`<p class="row s${s.slot}">
          <span class="key-line" style="background: var(--c)"></span>
          <strong>${this.format(valueAt(s.points, t))}</strong>
          <span class="lbl">${s.label}</span>
        </p>`,
      )}
      ${active.map(
        (b) => html`<p class="row"><span class="key-rect band-${b.tone}-bg"></span><span class="lbl">${b.label}</span></p>`,
      )}
    </div>`;
  }

  protected _renderPlot(): TemplateResult {
    const w = this._w;
    const h = PLOT_H + M.top + M.bottom;
    const ticks = this._yDomain();
    const lo = ticks[0]!;
    const hi = ticks[ticks.length - 1]!;
    const y = (v: number): number => M.top + PLOT_H - ((v - lo) / (hi - lo || 1)) * PLOT_H;
    const digits = tickDigits(ticks);
    const { ticks: xt, step } = timeTicks(this.start, this.end, Math.max(2, Math.floor(this._plotW / 72)));
    const xFmt =
      step < DAY_MS
        ? this._dateFmt({ hour: "2-digit", minute: "2-digit" })
        : this._dateFmt({ weekday: "short", day: "numeric" });
    const base = y(clamp(0, lo, hi));
    const cursorX = this._cursor === null ? null : this._x(this._cursor);
    const bottom = M.top + PLOT_H;

    return html`<div
        class="plot-inner"
        tabindex="0"
        role="group"
        aria-label=${`${this.heading}. Use the arrow keys to read values.`}
        @keydown=${(e: KeyboardEvent) => this._onKey(e, (d) => this._moveCursor(d))}
        @blur=${() => {
          this._kbd = false;
          this._cursor = null;
        }}
      >
        <svg
          class="chart"
          viewBox="0 0 ${w} ${h}"
          width=${w}
          height=${h}
          role="img"
          aria-labelledby="svg-title svg-desc"
          @pointermove=${(e: PointerEvent) => {
            const px = clamp(this._svgX(e), M.left, w - M.right);
            this._kbd = false;
            this._cursor = this.start + ((px - M.left) / this._plotW) * (this.end - this.start);
          }}
          @pointerleave=${() => {
            if (!this._kbd) this._cursor = null;
          }}
        >
          ${svg`<title id="svg-title">${this.heading}</title>
          <desc id="svg-desc">${this.description}</desc>
          <g class="bands">
            ${this.bands.flatMap((b) =>
              b.intervals
                .filter(([a, z]) => z > this.start && a < this.end)
                .map(([a, z]) => {
                  const x0 = this._x(Math.max(a, this.start));
                  const x1 = this._x(Math.min(z, this.end));
                  return svg`<rect class="band-${b.tone}" x=${f1(x0)} y=${M.top} width=${f1(Math.max(1, x1 - x0))} height=${PLOT_H}></rect>`;
                }),
            )}
          </g>
          <g class="grid">
            ${ticks.map((v) => svg`<line x1=${M.left} x2=${w - M.right} y1=${f1(y(v))} y2=${f1(y(v))}></line>`)}
          </g>
          ${ticks.map(
            (v) => svg`<text class="tick" x=${M.left - 6} y=${f1(y(v))} dy="0.32em" text-anchor="end">${this._num(v, digits)}</text>`,
          )}
          ${this.unit ? svg`<text class="tick" x=${M.left - 6} y=${M.top - 12} text-anchor="end">${this.unit}</text>` : nothing}
          ${this.zeroLine && lo < 0 && hi > 0
            ? svg`<line class="axis-line" x1=${M.left} x2=${w - M.right} y1=${f1(y(0))} y2=${f1(y(0))}></line>`
            : nothing}
          <line class="axis-line" x1=${M.left} x2=${w - M.right} y1=${bottom} y2=${bottom}></line>
          ${xt.map((t) => {
            const x = this._x(t);
            const anchor = x < M.left + 24 ? "start" : x > w - M.right - 24 ? "end" : "middle";
            return svg`<text class="tick" x=${f1(x)} y=${bottom + 16} text-anchor=${anchor}>${xFmt.format(t)}</text>`;
          })}
          ${this.series.map((s) => {
            const runs = this._runs(s, y);
            const line = runs.map((r) => `M${r.map(([a, b]) => `${f1(a)},${f1(b)}`).join("L")}`).join("");
            const area = s.area
              ? runs
                  .map(
                    (r) =>
                      `M${f1(r[0]![0])},${f1(base)}L${r.map(([a, b]) => `${f1(a)},${f1(b)}`).join("L")}L${f1(r[r.length - 1]![0])},${f1(base)}Z`,
                  )
                  .join("")
              : "";
            return svg`<g class="s${s.slot}">
              ${area ? svg`<path class="area" d=${area}></path>` : nothing}
              <path class="line" d=${line}></path>
            </g>`;
          })}
          ${cursorX === null
            ? nothing
            : svg`<line class="cross" x1=${f1(cursorX)} x2=${f1(cursorX)} y1=${M.top} y2=${bottom}></line>
              ${this.series.map((s) => {
                const v = valueAt(s.points, this._cursor!);
                return v === null
                  ? nothing
                  : svg`<circle class="dot s${s.slot}" cx=${f1(cursorX)} cy=${f1(y(v))} r="4"></circle>`;
              })}`}`}
        </svg>
      </div>
      ${this._renderTip()}`;
  }

  protected _renderTable(): TemplateResult {
    let step = this.tableStep;
    while ((this.end - this.start) / step > MAX_TABLE_ROWS) step *= 2;
    // Rows on local clock hours divisible by the step (00, 06, 12, 18 for 6 h).
    const rows: number[] = [];
    const d = new Date(this.start);
    d.setMinutes(0, 0, 0);
    const hours = Math.max(1, Math.round(step / HOUR_MS));
    while (d.getTime() < this.start || (hours < 24 && d.getHours() % hours !== 0)) d.setHours(d.getHours() + 1);
    for (; d.getTime() <= this.end; d.setHours(d.getHours() + hours)) rows.push(d.getTime());
    return html`<table>
      <caption>${this.heading}${this.unit ? ` (${this.unit})` : ""}, value in force at each time</caption>
      <thead>
        <tr>
          <th scope="col">Time</th>
          ${this.series.map((s) => html`<th scope="col">${s.label}</th>`)}
          ${this.bands.map((b) => html`<th scope="col">${b.label}</th>`)}
        </tr>
      </thead>
      <tbody>
        ${rows.map(
          (t) => html`<tr>
            <th scope="row">${this._when(t)}</th>
            ${this.series.map((s) => html`<td>${this.format(valueAt(s.points, t))}</td>`)}
            ${this.bands.map(
              (b) => html`<td>${b.intervals.some(([a, z]) => t >= a && t < z) ? "Yes" : "No"}</td>`,
            )}
          </tr>`,
        )}
      </tbody>
    </table>`;
  }

  static override styles = [
    ...ChartBase.styles,
    css`
      .band-neutral-bg {
        background: color-mix(in srgb, var(--_fg) 14%, transparent);
      }
      .band-violet-bg {
        background: color-mix(in srgb, var(--c-violet) 35%, transparent);
      }
      .plot-inner {
        border-radius: 4px;
      }
      .plot-inner:focus-visible {
        outline: 3px solid var(--_focus);
        outline-offset: 2px;
      }
    `,
  ];
}

export class AdlarBarChart extends ChartBase {
  declare bars: DayValue[];

  static override properties = {
    ...ChartBase.properties,
    bars: { attribute: false },
  };

  constructor() {
    super();
    this.bars = [];
  }

  protected _hasData(): boolean {
    return this.bars.some((b) => b.v !== null);
  }

  protected _renderLegend(): typeof nothing {
    return nothing; // One series: the heading names it.
  }

  private _day(t: number, long = false): string {
    return this._dateFmt(
      long ? { weekday: "short", day: "numeric", month: "short" } : this.bars.length > 10 ? { day: "numeric" } : { weekday: "short" },
    ).format(t);
  }

  protected _cursorText(): string {
    const b = this._cursor === null ? undefined : this.bars[this._cursor];
    return b ? `${this._day(b.t, true)}: ${this.format(b.v)}` : "";
  }

  private _moveCursor(dir: -1 | 1 | "home" | "end"): void {
    const n = this.bars.length;
    if (!n) return;
    if (dir === "home") this._cursor = 0;
    else if (dir === "end") this._cursor = n - 1;
    else this._cursor = clamp((this._cursor ?? n - 1) + dir, 0, n - 1);
  }

  protected _renderPlot(): TemplateResult {
    const w = this._w;
    const h = PLOT_H + M.top + M.bottom;
    const n = Math.max(1, this.bars.length);
    const plotW = w - M.left - M.right;
    const values = this.bars.map((b) => b.v ?? 0);
    const ticks = niceTicks(Math.min(0, ...values), Math.max(...values, 0) || 1, 4);
    const lo = ticks[0]!;
    const hi = ticks[ticks.length - 1]!;
    const y = (v: number): number => M.top + PLOT_H - ((v - lo) / (hi - lo || 1)) * PLOT_H;
    const digits = tickDigits(ticks);
    const band = plotW / n;
    const barW = Math.max(2, Math.min(24, band - 2));
    const base = y(0);
    const bottom = M.top + PLOT_H;
    const labelEvery = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(plotW / 44))));
    let maxIdx = -1;
    this.bars.forEach((b, i) => {
      if (b.v !== null && (maxIdx < 0 || b.v > (this.bars[maxIdx]!.v ?? -Infinity))) maxIdx = i;
    });
    const cur = this._cursor;

    const barPath = (x: number, v: number): string => {
      const top = y(v);
      const hgt = base - top;
      if (hgt <= 0.5) return "";
      const r = Math.min(4, barW / 2, hgt);
      return `M${f1(x)},${f1(base)}V${f1(top + r)}Q${f1(x)},${f1(top)} ${f1(x + r)},${f1(top)}H${f1(x + barW - r)}Q${f1(x + barW)},${f1(top)} ${f1(x + barW)},${f1(top + r)}V${f1(base)}Z`;
    };

    const tipB = cur === null ? undefined : this.bars[cur];
    const tipPct = cur === null ? 0 : ((M.left + band * (cur + 0.5)) / w) * 100;

    return html`<div
        class="plot-inner"
        tabindex="0"
        role="group"
        aria-label=${`${this.heading}. Use the arrow keys to read values.`}
        @keydown=${(e: KeyboardEvent) => this._onKey(e, (d) => this._moveCursor(d))}
        @blur=${() => {
          this._kbd = false;
          this._cursor = null;
        }}
      >
        <svg
          class="chart"
          viewBox="0 0 ${w} ${h}"
          width=${w}
          height=${h}
          role="img"
          aria-labelledby="svg-title svg-desc"
          @pointermove=${(e: PointerEvent) => {
            const i = Math.floor((this._svgX(e) - M.left) / band);
            this._kbd = false;
            this._cursor = i >= 0 && i < n ? i : null;
          }}
          @pointerleave=${() => {
            if (!this._kbd) this._cursor = null;
          }}
        >
          ${svg`<title id="svg-title">${this.heading}</title>
          <desc id="svg-desc">${this.description}</desc>
          <g class="grid">
            ${ticks.map((v) => svg`<line x1=${M.left} x2=${w - M.right} y1=${f1(y(v))} y2=${f1(y(v))}></line>`)}
          </g>
          ${ticks.map(
            (v) => svg`<text class="tick" x=${M.left - 6} y=${f1(y(v))} dy="0.32em" text-anchor="end">${this._num(v, digits)}</text>`,
          )}
          ${this.unit ? svg`<text class="tick" x=${M.left - 6} y=${M.top - 12} text-anchor="end">${this.unit}</text>` : nothing}
          ${this.bars.map((b, i) => {
            const x = M.left + band * i + (band - barW) / 2;
            return svg`${b.v === null ? nothing : svg`<path class="bar ${cur === i ? "hover" : ""}" d=${barPath(x, b.v)}></path>`}
              ${i % labelEvery === 0 || i === n - 1
                ? svg`<text class="tick" x=${f1(x + barW / 2)} y=${bottom + 16} text-anchor="middle">${this._day(b.t)}</text>`
                : nothing}`;
          })}
          ${maxIdx >= 0 && band >= 28
            ? svg`<text class="bar-label" x=${f1(M.left + band * (maxIdx + 0.5))} y=${f1(y(this.bars[maxIdx]!.v!) - 6)} text-anchor="middle">${this.format(this.bars[maxIdx]!.v)}</text>`
            : nothing}
          <line class="axis-line" x1=${M.left} x2=${w - M.right} y1=${f1(base)} y2=${f1(base)}></line>`}
        </svg>
      </div>
      ${tipB
        ? html`<div
            class="tip"
            aria-hidden="true"
            style=${tipPct > 55 ? `inset-inline-end: ${100 - tipPct + 3}%` : `inset-inline-start: ${tipPct + 3}%`}
          >
            <p class="when">${this._day(tipB.t, true)}</p>
            <p><strong>${this.format(tipB.v)}</strong></p>
          </div>`
        : nothing}`;
  }

  protected _renderTable(): TemplateResult {
    return html`<table>
      <caption>${this.heading}${this.unit ? ` (${this.unit})` : ""} per day</caption>
      <thead>
        <tr><th scope="col">Day</th><th scope="col">${this.heading}</th></tr>
      </thead>
      <tbody>
        ${this.bars.map(
          (b) => html`<tr><th scope="row">${this._day(b.t, true)}</th><td>${this.format(b.v)}</td></tr>`,
        )}
      </tbody>
    </table>`;
  }
}

if (!customElements.get("adlar-time-chart")) customElements.define("adlar-time-chart", AdlarTimeChart);
if (!customElements.get("adlar-bar-chart")) customElements.define("adlar-bar-chart", AdlarBarChart);

declare global {
  interface HTMLElementTagNameMap {
    "adlar-time-chart": AdlarTimeChart;
    "adlar-bar-chart": AdlarBarChart;
  }
}
