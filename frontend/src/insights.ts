// Insights views: per-room history, learned heat-up rate and pre-heat accuracy
// (/room/<id>/insights) and the house view (/insights). Data comes from HA's recorder.

import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { mdiArrowLeft, mdiChartLine } from "@mdi/js";
import { errorMessage, fetchCop, fetchRoomInsights, resetLearning } from "./api";
import type { ChartBand, ChartSeries } from "./chart";
import "./chart";
import {
  DAY_MS,
  HOUR_MS,
  attributePoints,
  daySlots,
  fetchDaily,
  fetchHistory,
  fetchSeries,
  type DailyResult,
  intervals,
  isoDayStart,
  statePoints,
  type ChartPoint,
  type DayValue,
  type Interval,
} from "./recorder";
import { sharedStyles } from "./styles";
import type {
  AccuracyEntry,
  CopFigures,
  CopResult,
  CopWindow,
  HistoryResult,
  HistoryState,
  HomeAssistant,
  HubConfig,
  HubStatus,
  LearningConfidence,
  PreheatStatus,
  RoomInsights,
  RoomLearning,
  RoomStatus,
  WaterHeaterStatus,
} from "./types";
import {
  entityName,
  fireEvent,
  fmtCost,
  fmtNum,
  fmtTemp,
  fmtTime,
  fmtWhen,
  icon,
  locale,
  parseTime,
  tempUnit,
} from "./util";

type Range = "24h" | "7d";
const RANGES: { value: Range; label: string; ms: number; tableStep: number }[] = [
  { value: "24h", label: "24 hours", ms: DAY_MS, tableStep: HOUR_MS },
  { value: "7d", label: "7 days", ms: 7 * DAY_MS, tableStep: 6 * HOUR_MS },
];
const DAY_RANGES = [7, 30] as const;
type Days = (typeof DAY_RANGES)[number];

const REFRESH_MS = 5 * 60e3;

const CONFIDENCE: Record<LearningConfidence, { label: string; help: string }> = {
  low: {
    label: "Low",
    help: "Fewer than 3 heat-ups measured yet; pre-heat uses the default 1.0 °C per hour.",
  },
  medium: { label: "Medium", help: "Learned from 3 to 9 heat-ups." },
  high: { label: "High", help: "Learned from 10 or more heat-ups." },
};

const rangeOf = (r: Range): (typeof RANGES)[number] => RANGES.find((x) => x.value === r) ?? RANGES[0]!;

const isOn = (row: HistoryState): boolean => row.s === "on";
const isHeating = (row: HistoryState): boolean => row.a?.hvac_action === "heating";
const isPreheat = (row: HistoryState): boolean =>
  row.a?.preheat_active === true || row.a?.effective_mode === "preheat";

export const accuracyText = (e: AccuracyEntry): string => {
  const m = e.minutes_late;
  if (m === null || m === undefined || !Number.isFinite(m)) return "Not reached within 2 hours";
  const r = Math.round(m);
  if (r === 0) return "On time";
  return r > 0 ? `${r} min late` : `${-r} min early`;
};

export const rateText = (hass: HomeAssistant, l: RoomLearning | null | undefined): string =>
  l?.rate_c_per_h === null || l?.rate_c_per_h === undefined
    ? "—"
    : `${fmtNum(hass, l.rate_c_per_h, 1)} °C/h`;

export const preheatText = (hass: HomeAssistant, p: PreheatStatus | null | undefined): string => {
  const start = parseTime(p?.start_at);
  const target = parseTime(p?.for_change_at);
  if (p?.active) {
    return target ? `Pre-heating for comfort at ${fmtWhen(hass, target)}` : "Pre-heating now";
  }
  if (start && target) {
    return `Pre-heat from ${fmtWhen(hass, start)} for comfort at ${fmtWhen(hass, target)}`;
  }
  return "";
};

/** Segmented single-choice control (radio group), used as the view's filter row. */
const renderSegments = <T extends string | number>(
  name: string,
  legend: string,
  options: { value: T; label: string }[],
  current: T,
  onChange: (v: T) => void,
): TemplateResult => html`<fieldset class="segments">
  <legend class="seg-legend">${legend}</legend>
  <div class="seg-row">
    ${options.map(
      (o) => html`<label class="seg">
        <input
          type="radio"
          name=${name}
          .checked=${o.value === current}
          @change=${() => onChange(o.value)}
        />
        <span>${o.label}</span>
      </label>`,
    )}
  </div>
</fieldset>`;

const insightStyles = css`
  :host {
    display: flex;
    flex-direction: column;
    gap: 16px;
    container-type: inline-size;
  }
  h2 {
    font-size: 1.25rem;
  }
  .card > h2,
  .card > h3 {
    margin-block-end: 8px;
  }
  .page-head {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .page-head a {
    color: var(--_fg2);
  }
  .filters {
    display: flex;
    flex-wrap: wrap;
    gap: 12px 24px;
    align-items: flex-end;
  }
  .segments {
    border: none;
    padding: 0;
    margin: 0;
  }
  .seg-legend {
    padding: 0;
    font-size: 0.875rem;
    color: var(--_fg2);
    font-weight: 400;
    margin-block-end: 4px;
  }
  .seg-row {
    display: inline-flex;
    border: 1px solid var(--_divider);
    border-radius: 20px;
    overflow: hidden;
  }
  .seg {
    position: relative;
    display: inline-grid;
    place-items: center;
  }
  .seg input {
    position: absolute;
    inset: 0;
    inline-size: 100%;
    block-size: 100%;
    opacity: 0;
    margin: 0;
    cursor: pointer;
  }
  .seg span {
    padding: 0.45em 1em;
    min-block-size: 40px;
    display: inline-flex;
    align-items: center;
    font-size: 0.875rem;
  }
  .seg + .seg span {
    border-inline-start: 1px solid var(--_divider);
  }
  .seg input:checked + span {
    background: var(--_accent);
    color: var(--_on-accent);
  }
  .seg input:focus-visible + span {
    outline: 3px solid var(--_focus);
    outline-offset: -3px;
  }
  .charts {
    display: grid;
    gap: 16px;
    grid-template-columns: minmax(0, 1fr);
  }
  @container (min-width: 900px) {
    .charts.two {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }
  .note {
    margin: 0;
    font-size: 0.875rem;
  }
  .tiles {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 9rem), 1fr));
    gap: 12px;
    margin: 0 0 12px;
  }
  .tiles div {
    min-inline-size: 0;
  }
  .tiles dt {
    color: var(--_fg2);
    font-size: 0.875rem;
  }
  .tiles dd {
    margin: 0;
    font-size: 1.5rem;
    font-weight: 500;
  }
  .table-wrap {
    overflow: auto;
    border: 1px solid var(--_divider);
    border-radius: 8px;
  }
  table {
    border-collapse: separate;
    border-spacing: 0;
    inline-size: 100%;
    font-size: 0.875rem;
  }
  caption {
    text-align: start;
    padding: 8px 10px;
    color: var(--_fg2);
  }
  th,
  td {
    text-align: start;
    padding: 8px 10px;
    border-block-end: 1px solid var(--_divider);
    white-space: nowrap;
  }
  td.num,
  th.num {
    text-align: end;
    font-variant-numeric: tabular-nums;
  }
  thead th {
    font-weight: 500;
    color: var(--_fg2);
  }
  tbody th {
    font-weight: 500;
  }
  tbody th a {
    color: var(--_accent);
  }
  .points {
    margin-block-start: 12px;
  }
  .points summary {
    cursor: pointer;
    min-block-size: 32px;
    font-weight: 500;
  }
  .row-actions {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    align-items: center;
    margin-block-start: 12px;
  }
  .row-actions p {
    margin: 0;
  }
`;

/** Shared plumbing for both views: keyed loads, periodic refresh, navigation. */
abstract class InsightsBase extends LitElement {
  declare hass: HomeAssistant;
  declare entryId: string;
  declare config: HubConfig;
  declare status: HubStatus | null;
  declare isAdmin: boolean;
  declare basePath: string;

  private _key = "";
  private _timer: ReturnType<typeof setInterval> | undefined;
  protected _seq = 0;

  constructor() {
    super();
    this.status = null;
    this.isAdmin = false;
    this.basePath = "";
  }

  /** What the loaded data depends on; a change triggers a reload. */
  protected abstract _loadKey(): string;
  /** `force`: the 5-minute refresh (cached data is replaced in the background). */
  protected abstract _load(force?: boolean): Promise<void>;

  override connectedCallback(): void {
    super.connectedCallback();
    this._timer = setInterval(() => {
      if (this._key && document.visibilityState === "visible") void this._load(true);
    }, REFRESH_MS);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    clearInterval(this._timer);
    this._timer = undefined;
    this._key = "";
  }

  protected override updated(): void {
    if (!this.hass) return;
    const key = this._loadKey();
    if (key && key !== this._key) {
      this._key = key;
      void this._load();
    }
  }

  protected get _dark(): boolean {
    return this.hass.themes?.darkMode ?? false;
  }

  protected _nav(e: MouseEvent, href: string): void {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) {
      return;
    }
    e.preventDefault();
    fireEvent(this, "hub-navigate", { path: href });
  }

  protected _tempFmt = (v: number | null): string => fmtTemp(this.hass, v);
  protected _pctFmt = (v: number | null): string => fmtNum(this.hass, v, 0, "%");
}

interface RoomHistory {
  start: number;
  end: number;
  temp: ChartPoint[];
  target: ChartPoint[];
  calling: Interval[];
  preheat: Interval[];
  valve: ChartPoint[] | null;
}

export class AdlarRoomInsights extends InsightsBase {
  declare roomId: string;
  declare private _range: Range;
  declare private _hist: RoomHistory | null;
  declare private _loading: boolean;
  declare private _histError: string;
  declare private _insights: RoomInsights | null;
  declare private _resetting: boolean;

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    config: { attribute: false },
    status: { attribute: false },
    isAdmin: { attribute: false },
    basePath: { attribute: false },
    roomId: { attribute: false },
    _range: { state: true },
    _hist: { state: true },
    _loading: { state: true },
    _histError: { state: true },
    _insights: { state: true },
    _resetting: { state: true },
  };

  private _insightsFor = "";

  constructor() {
    super();
    this.roomId = "";
    this._range = "24h";
    this._hist = null;
    this._loading = false;
    this._histError = "";
    this._insights = null;
    this._resetting = false;
  }

  private get _rs(): RoomStatus | undefined {
    return this.status?.rooms.find((r) => r.id === this.roomId);
  }

  protected override willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("roomId") && this._insightsFor !== this.roomId) {
      this._hist = null;
      this._insights = null;
    }
  }

  protected override updated(): void {
    super.updated();
    if (this.hass && this.roomId && this._insightsFor !== this.roomId) {
      this._insightsFor = this.roomId;
      void this._loadInsights();
    }
  }

  protected _loadKey(): string {
    const e = this._rs?.entities;
    if (!this.roomId || !this.status) return "";
    return [this.roomId, this._range, e?.climate, e?.valve, e?.calling].join("|");
  }

  private async _loadInsights(): Promise<void> {
    const roomId = this.roomId;
    try {
      const res = await fetchRoomInsights(this.hass, this.entryId, roomId);
      if (roomId === this.roomId) this._insights = res;
    } catch {
      // Fall back to the learning summary and last 5 entries carried in the status.
      if (roomId === this.roomId) this._insights = null;
    }
  }

  protected async _load(): Promise<void> {
    const rs = this._rs;
    const ents = rs?.entities;
    const seq = ++this._seq;
    const r = rangeOf(this._range);
    const end = Date.now();
    const start = end - r.ms;
    const climate = ents?.climate ?? null;
    const valve = ents?.valve ?? null;
    const calling = ents?.calling ?? null;
    if (!climate && !valve) {
      this._hist = null;
      this._loading = false;
      return;
    }
    this._loading = true;
    try {
      const [clim, sens] = await Promise.all([
        climate
          ? fetchHistory(this.hass, [climate], new Date(start), new Date(end), true)
          : Promise.resolve<HistoryResult>({}),
        fetchHistory(
          this.hass,
          [valve, calling].filter((x): x is string => !!x),
          new Date(start),
          new Date(end),
          false,
        ),
      ]);
      if (seq !== this._seq) return;
      const climRows = climate ? clim[climate] : undefined;
      this._hist = {
        start,
        end,
        temp: attributePoints(climRows, "current_temperature", start),
        target: attributePoints(climRows, "temperature", start),
        calling: calling
          ? intervals(sens[calling], isOn, start, end)
          : intervals(climRows, isHeating, start, end),
        preheat: intervals(climRows, isPreheat, start, end),
        valve: valve ? statePoints(sens[valve], start) : null,
      };
      this._histError = "";
    } catch (err) {
      if (seq === this._seq) this._histError = errorMessage(err);
    } finally {
      if (seq === this._seq) this._loading = false;
    }
  }

  private async _reset(): Promise<void> {
    const dlg = this.renderRoot.querySelector<HTMLDialogElement>("#confirm-reset");
    dlg?.close();
    this._resetting = true;
    try {
      await resetLearning(this.hass, this.entryId, this.roomId);
      await this._loadInsights();
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._resetting = false;
    }
  }

  private _renderCharts(name: string): TemplateResult {
    const h = this._hist;
    const ents = this._rs?.entities;
    const r = rangeOf(this._range);
    if (!ents?.climate && !ents?.valve) {
      return html`<p class="note muted">
        History is not available for this room yet (no room entities reported by the hub).
      </p>`;
    }
    if (this._histError) {
      return html`<p class="note muted">History could not be loaded: ${this._histError}</p>`;
    }
    const start = h?.start ?? Date.now() - r.ms;
    const end = h?.end ?? Date.now();
    const series: ChartSeries[] = [
      { key: "temp", label: "Temperature", slot: 1, points: h?.temp ?? [] },
      { key: "target", label: "Target", slot: 2, points: h?.target ?? [], step: true },
    ];
    const bands: ChartBand[] = [
      { key: "calling", label: "Calling for heat", tone: "neutral", intervals: h?.calling ?? [] },
      { key: "preheat", label: "Pre-heat", tone: "violet", intervals: h?.preheat ?? [] },
    ];
    const lc = locale(this.hass);
    return html`<div class="charts">
      ${ents.climate
        ? html`<adlar-time-chart
            class="card"
            heading="Temperature and target"
            description=${`Line chart of the temperature in ${name} and its target over the last ${r.label}. Shaded where the room called for heat (grey) or pre-heated (violet).`}
            .unit=${tempUnit(this.hass)}
            .locale=${lc}
            ?dark=${this._dark}
            ?loading=${this._loading}
            .start=${start}
            .end=${end}
            .series=${series}
            .bands=${bands}
            .tableStep=${r.tableStep}
            .format=${this._tempFmt}
          ></adlar-time-chart>`
        : nothing}
      ${ents.valve
        ? html`<adlar-time-chart
            class="card"
            heading="Valve opening"
            description=${`Area chart of the most-open radiator valve in ${name} over the last ${r.label}, 0 to 100 percent.`}
            unit="%"
            .locale=${lc}
            ?dark=${this._dark}
            ?loading=${this._loading}
            .start=${start}
            .end=${end}
            .series=${[{ key: "valve", label: "Valve", slot: 1, points: h?.valve ?? [], area: true }]}
            .domain=${[0, 100]}
            .tableStep=${r.tableStep}
            .format=${this._pctFmt}
          ></adlar-time-chart>`
        : nothing}
    </div>`;
  }

  private _renderLearning(rs: RoomStatus | undefined, name: string): TemplateResult {
    const learning = this._insights?.learning ?? rs?.learning ?? null;
    const conf = learning ? CONFIDENCE[learning.confidence] : null;
    const pre = preheatText(this.hass, rs?.preheat);
    const enabled = this.config.settings.preheat_enabled;
    return html`<section class="card" aria-labelledby="learn-title">
      <h2 id="learn-title">Heat-up rate and pre-heat</h2>
      <dl class="tiles">
        <div><dt>Heat-up rate</dt><dd>${rateText(this.hass, learning)}</dd></div>
        <div><dt>Confidence</dt><dd>${conf?.label ?? "—"}</dd></div>
        <div><dt>Heat-ups measured</dt><dd>${learning ? learning.samples : "—"}</dd></div>
      </dl>
      <p class="note muted">
        ${conf ? conf.help : "Nothing learned yet."} The rate is how fast ${name} warms while
        calling for heat, adjusted for the outdoor temperature.
      </p>
      <p class="note">
        ${enabled
          ? pre || "No pre-heat planned before the next comfort period."
          : "Pre-heat is switched off in Settings."}
      </p>
      ${this._renderPoints(learning)}
      ${this.isAdmin
        ? html`<div class="row-actions">
            <button
              class="btn danger"
              type="button"
              ?disabled=${this._resetting}
              @click=${() =>
                this.renderRoot.querySelector<HTMLDialogElement>("#confirm-reset")?.showModal()}
            >
              ${this._resetting ? "Resetting…" : "Reset learning"}
            </button>
          </div>
          <dialog id="confirm-reset" aria-labelledby="reset-title" aria-describedby="reset-desc">
            <h1 id="reset-title">Reset learning for ${name}?</h1>
            <p id="reset-desc">
              The learned heat-up rate is forgotten and pre-heat uses the default rate until the
              room has been measured again.
            </p>
            <div class="actions">
              <button class="btn" type="button" autofocus @click=${() =>
                this.renderRoot.querySelector<HTMLDialogElement>("#confirm-reset")?.close()}>
                Cancel
              </button>
              <button class="btn danger" type="button" @click=${() => void this._reset()}>
                Reset learning
              </button>
            </div>
          </dialog>`
        : nothing}
    </section>`;
  }

  /** The measured heat-ups behind the rate (room/insights only), newest first. */
  private _renderPoints(learning: RoomLearning | null): TemplateResult | typeof nothing {
    const pts = [...(learning?.points ?? [])].sort(
      (a, b) => (parseTime(b.at)?.getTime() ?? 0) - (parseTime(a.at)?.getTime() ?? 0),
    );
    if (!pts.length) return nothing;
    return html`<details class="points">
      <summary>Measured heat-ups (${pts.length})</summary>
      <div class="table-wrap" role="region" tabindex="0" aria-labelledby="pts-caption">
        <table>
          <caption id="pts-caption">
            Each heat-up's rate and the indoor-outdoor difference when it started; colder weather
            (a larger difference) usually means a slower rate.
          </caption>
          <thead>
            <tr>
              <th scope="col">Started</th>
              <th scope="col" class="num">Indoor − outdoor</th>
              <th scope="col" class="num">Rate</th>
            </tr>
          </thead>
          <tbody>
            ${pts.map(
              (p) => html`<tr>
                <th scope="row">${fmtWhen(this.hass, parseTime(p.at))}</th>
                <td class="num">${fmtNum(this.hass, p.delta_t, 1, "K")}</td>
                <td class="num">${fmtNum(this.hass, p.rate_c_per_h, 2)} °C/h</td>
              </tr>`,
            )}
          </tbody>
        </table>
      </div>
    </details>`;
  }

  private _renderAccuracy(rs: RoomStatus | undefined): TemplateResult {
    const list = [...(this._insights?.accuracy ?? rs?.accuracy ?? [])].sort(
      (a, b) => (parseTime(b.change_at)?.getTime() ?? 0) - (parseTime(a.change_at)?.getTime() ?? 0),
    );
    return html`<section class="card" aria-labelledby="acc-title">
      <h2 id="acc-title">Pre-heat accuracy</h2>
      ${list.length
        ? html`<div class="table-wrap" role="region" tabindex="0" aria-labelledby="acc-caption">
            <table>
              <caption id="acc-caption">
                Was the room at its comfort temperature when each comfort period started? Newest first.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Comfort period started</th>
                  <th scope="col">Comfort reached</th>
                  <th scope="col">Result</th>
                </tr>
              </thead>
              <tbody>
                ${list.map((e) => {
                  const reached = parseTime(e.reached_at);
                  return html`<tr>
                    <th scope="row">${fmtWhen(this.hass, parseTime(e.change_at))}</th>
                    <td>${reached ? fmtTime(this.hass, reached) : "—"}</td>
                    <td>${accuracyText(e)}</td>
                  </tr>`;
                })}
              </tbody>
            </table>
          </div>`
        : html`<p class="note muted">
            Nothing recorded yet. An entry is added each time a comfort period starts.
          </p>`}
    </section>`;
  }

  protected override render(): TemplateResult {
    const room = this.config.rooms.find((r) => r.id === this.roomId);
    const rs = this._rs;
    const back = `${this.basePath}/insights`;
    if (!room) {
      return html`<div class="card">
        <h2>Room not found</h2>
        <p class="muted">This room no longer exists.</p>
      </div>`;
    }
    const name = rs?.name ?? room.name;
    return html`
      <div class="page-head">
        <a class="icon-btn" href=${back} aria-label="Back to insights" @click=${(e: MouseEvent) => this._nav(e, back)}
          >${icon(mdiArrowLeft)}</a
        >
        <h2>${name}: insights</h2>
      </div>
      <div class="filters">
        ${renderSegments("room-range", "Period", RANGES, this._range, (v) => (this._range = v))}
      </div>
      ${this._renderCharts(name)}
      ${this._renderLearning(rs, name)}
      ${this._renderAccuracy(rs)}
    `;
  }

  static override styles = [sharedStyles, insightStyles];
}

interface HouseHistory {
  start: number;
  end: number;
  demand: ChartPoint[];
  adjustment: ChartPoint[];
  flow: ChartPoint[];
  ret: ChartPoint[];
  outdoor: ChartPoint[];
}

interface Daily {
  energy: DayValue[] | null;
  cost: DayValue[] | null;
}

/** Recorder data of one water heater (Fjord): tank vs setpoint and daily totals. */
interface WaterData {
  start: number;
  end: number;
  temp: ChartPoint[];
  setpoint: ChartPoint[];
  energy: DayValue[] | null;
  cost: DayValue[] | null;
  noStats: string[];
}

/**
 * Session cache of the house view's recorder data, per (entry, part, range / days, entity ids):
 * switching tabs and coming back renders at once; data older than the refresh period is
 * re-read in the background.
 */
const CACHE = new Map<string, { at: number; data: unknown }>();
const CACHE_MAX = 60;

const cacheGet = <T>(key: string): { at: number; data: T } | undefined =>
  CACHE.get(key) as { at: number; data: T } | undefined;

const cacheSet = (key: string, data: unknown): void => {
  CACHE.delete(key);
  CACHE.set(key, { at: Date.now(), data });
  while (CACHE.size > CACHE_MAX) {
    const oldest = CACHE.keys().next().value;
    if (oldest === undefined) break;
    CACHE.delete(oldest);
  }
};

type PartName = "demand" | "adjustment" | "temps" | "daily" | "cop" | `water:${string}`;

const COP_WINDOWS: { key: CopWindow; label: string }[] = [
  { key: "24h", label: "24 hours" },
  { key: "7d", label: "7 days" },
  { key: "30d", label: "30 days" },
];

/** End of a chart window: the next full minute (a reload within the minute keeps its key). */
const windowEnd = (): number => Math.ceil(Date.now() / 60e3) * 60e3;

export class AdlarHubInsights extends InsightsBase {
  declare private _range: Range;
  declare private _days: Days;
  declare private _hist: HouseHistory | null;
  declare private _daily: Daily | null;
  declare private _noStats: string[];
  declare private _busy: Record<string, boolean>;
  declare private _errors: Record<string, string>;
  declare private _resetting: boolean;
  declare private _water: Record<string, WaterData>;
  declare private _cop: CopResult | null;

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    config: { attribute: false },
    status: { attribute: false },
    isAdmin: { attribute: false },
    basePath: { attribute: false },
    _range: { state: true },
    _days: { state: true },
    _hist: { state: true },
    _daily: { state: true },
    _noStats: { state: true },
    _busy: { state: true },
    _errors: { state: true },
    _resetting: { state: true },
    _water: { state: true },
    _cop: { state: true },
  };

  /** Current key per part: a response for an older key is dropped. */
  private _partKeys: Partial<Record<PartName, string>> = {};

  constructor() {
    super();
    this._range = "24h";
    this._days = 7;
    this._hist = null;
    this._daily = null;
    this._noStats = [];
    this._busy = {};
    this._errors = {};
    this._resetting = false;
    this._water = {};
    this._cop = null;
  }

  protected _loadKey(): string {
    if (!this.status) return "";
    const e = this.status.entities;
    return [
      this._range,
      this._days,
      e?.demand,
      e?.flow_adjustment,
      e?.flow_temp,
      e?.return_temp,
      e?.outdoor_temp,
      e?.energy_today,
      e?.cost_today,
      ...(this.status.water_heaters ?? []).map((w) =>
        [
          w.entry_id,
          w.entities.water_heater,
          w.entities.water_temp,
          w.entities.setpoint,
          w.entities.energy_today,
          w.entities.cost_today,
        ].join(","),
      ),
    ].join("|");
  }

  /**
   * Load one part: a cached result renders at once; it is re-read when missing, older than the
   * refresh period or `force`d (in the background, keeping what is shown). Every part renders
   * as soon as its own data arrives.
   */
  private async _part<T>(
    name: PartName,
    key: string,
    force: boolean,
    load: () => Promise<T>,
    apply: (data: T) => void,
  ): Promise<void> {
    const cacheKey = `${this.entryId}|${name}|${key}`;
    this._partKeys[name] = key;
    const hit = cacheGet<T>(cacheKey);
    if (hit) apply(hit.data);
    if (hit && !force && Date.now() - hit.at < REFRESH_MS) return;
    if (!hit) this._busy = { ...this._busy, [name]: true };
    try {
      const data = await load();
      if (this._partKeys[name] !== key) return;
      cacheSet(cacheKey, data);
      apply(data);
      if (this._errors[name]) this._errors = { ...this._errors, [name]: "" };
    } catch (err) {
      if (this._partKeys[name] === key && !hit) {
        this._errors = { ...this._errors, [name]: errorMessage(err) };
      }
    } finally {
      if (this._partKeys[name] === key && this._busy[name]) {
        this._busy = { ...this._busy, [name]: false };
      }
    }
  }

  private _patchHist(start: number, end: number, patch: Partial<HouseHistory>): void {
    const h = this._hist;
    const base: HouseHistory =
      h && h.start === start && h.end === end
        ? h
        : {
            start,
            end,
            demand: h?.demand ?? [],
            adjustment: h?.adjustment ?? [],
            flow: h?.flow ?? [],
            ret: h?.ret ?? [],
            outdoor: h?.outdoor ?? [],
          };
    this._hist = { ...base, ...patch };
  }

  protected async _load(force = false): Promise<void> {
    const e = this.status?.entities;
    const r = rangeOf(this._range);
    const end = windowEnd();
    const start = end - r.ms;
    if (!this._hist || this._hist.end - this._hist.start !== r.ms) {
      // another range: drop the old range's points while the new ones load
      this._hist = { start, end, demand: [], adjustment: [], flow: [], ret: [], outdoor: [] };
    }
    const pick = (pts: Record<string, ChartPoint[]>, id: string | null | undefined): ChartPoint[] =>
      (id ? pts[id] : undefined) ?? [];
    const series = (
      name: PartName,
      ids: (string | null | undefined)[],
      toHist: (pts: Record<string, ChartPoint[]>) => Partial<HouseHistory>,
    ): Promise<void> => {
      const present = ids.filter((x): x is string => !!x);
      if (!present.length) return Promise.resolve();
      return this._part<{ start: number; end: number; pts: Record<string, ChartPoint[]> }>(
        name,
        [this._range, ...present].join(","),
        force,
        async () => ({ start, end, pts: await fetchSeries(this.hass, present, start, end) }),
        (d) => this._patchHist(d.start, d.end, toHist(d.pts)),
      );
    };
    await Promise.all([
      series("demand", [e?.demand], (p) => ({ demand: pick(p, e?.demand) })),
      series("adjustment", [e?.flow_adjustment], (p) => ({ adjustment: pick(p, e?.flow_adjustment) })),
      series("temps", [e?.flow_temp, e?.return_temp, e?.outdoor_temp], (p) => ({
        flow: pick(p, e?.flow_temp),
        ret: pick(p, e?.return_temp),
        outdoor: pick(p, e?.outdoor_temp),
      })),
      this._loadDaily(force),
      this._loadWater(force),
      this._loadCop(force),
    ]);
  }

  /** Energy-based COP of the heat pump's ledger (windows, system and per day). */
  private async _loadCop(force: boolean): Promise<void> {
    if (!this.entryId) return;
    await this._part<CopResult>(
      "cop",
      String(this._days),
      force,
      () => fetchCop(this.hass, this.entryId, this._days),
      (d) => (this._cop = d),
    );
  }

  /** Daily energy and cost: daily statistics; without them only today (never days of history). */
  private async _loadDaily(force: boolean): Promise<void> {
    const e = this.status?.entities;
    const ids = [e?.energy_today, e?.cost_today].filter((x): x is string => !!x);
    if (!ids.length) {
      this._daily = null;
      this._noStats = [];
      return;
    }
    const slots = daySlots(this._days);
    await this._part<DailyResult>(
      "daily",
      [this._days, slots[0]!.t, ...ids].join(","),
      force,
      () => fetchDaily(this.hass, ids, slots),
      (d) => {
        this._daily = {
          energy: e?.energy_today ? (d.values[e.energy_today] ?? null) : null,
          cost: e?.cost_today ? (d.values[e.cost_today] ?? null) : null,
        };
        this._noStats = d.noStats;
      },
    );
  }

  /**
   * Water heaters: tank temperature and setpoint (the water heater entity's attributes, else
   * statistics of the temperature / setpoint sensors) over the trends range, and daily energy
   * and cost. Each heater is its own part.
   */
  private async _loadWater(force: boolean): Promise<void> {
    const heaters = this.status?.water_heaters ?? [];
    if (!heaters.length) {
      this._water = {};
      return;
    }
    const r = rangeOf(this._range);
    const end = windowEnd();
    const start = end - r.ms;
    const slots = daySlots(this._days);
    await Promise.all(
      heaters.map((w) => {
        const e = w.entities;
        const sensorIds = e.water_heater
          ? []
          : [e.water_temp, e.setpoint].filter((x): x is string => !!x);
        const dailyIds = [e.energy_today, e.cost_today].filter((x): x is string => !!x);
        return this._part<WaterData>(
          `water:${w.entry_id}`,
          [this._range, this._days, slots[0]!.t, e.water_heater, ...sensorIds, ...dailyIds].join(","),
          force,
          async () => {
            const [attrHist, pts, daily] = await Promise.all([
              e.water_heater
                ? fetchHistory(this.hass, [e.water_heater], new Date(start), new Date(end), true)
                : Promise.resolve<HistoryResult>({}),
              fetchSeries(this.hass, sensorIds, start, end),
              fetchDaily(this.hass, dailyIds, slots),
            ]);
            const rows = e.water_heater ? attrHist[e.water_heater] : undefined;
            return {
              start,
              end,
              temp: e.water_heater
                ? attributePoints(rows, "current_temperature", start)
                : ((e.water_temp ? pts[e.water_temp] : undefined) ?? []),
              setpoint: e.water_heater
                ? attributePoints(rows, "temperature", start)
                : ((e.setpoint ? pts[e.setpoint] : undefined) ?? []),
              energy: e.energy_today ? (daily.values[e.energy_today] ?? null) : null,
              cost: e.cost_today ? (daily.values[e.cost_today] ?? null) : null,
              noStats: daily.noStats,
            };
          },
          (data) => (this._water = { ...this._water, [w.entry_id]: data }),
        );
      }),
    );
  }

  /** Note under daily bars for sensors without daily statistics (today only). */
  private _noStatsNote(
    ids: (string | null | undefined)[],
    noStats: string[],
  ): TemplateResult | typeof nothing {
    const names = ids.filter((id): id is string => !!id && noStats.includes(id));
    if (!names.length) return nothing;
    return html`<p class="note muted">
      No daily statistics yet for ${names.map((id) => entityName(this.hass, id)).join(", ")}: only
      today is shown. The bars fill as Home Assistant builds the statistics.
    </p>`;
  }

  private _renderWaterHeater(w: WaterHeaterStatus): TemplateResult {
    const d = this._water[w.entry_id];
    const e = w.entities;
    const busy = this._busy[`water:${w.entry_id}`] ?? false;
    const error = this._errors[`water:${w.entry_id}`];
    const r = rangeOf(this._range);
    const lc = locale(this.hass);
    const start = d?.start ?? Date.now() - r.ms;
    const end = d?.end ?? Date.now();
    const slots = daySlots(this._days);
    const energyUnit = this._unitOf(e.energy_today, "kWh");
    const titleId = `water-${w.entry_id}`;
    const hasTemp = !!(e.water_heater || e.water_temp);
    const missing = (label: string) =>
      html`<div class="card"><h3>${label}</h3><p class="note muted">No sensor for this yet.</p></div>`;
    return html`<section class="section" aria-labelledby=${titleId}>
      <h2 id=${titleId}>Hot water: ${w.title}</h2>
      ${error
        ? html`<p class="note muted">History could not be loaded: ${error}</p>`
        : html`${hasTemp
              ? html`<adlar-time-chart
                  class="card"
                  heading="Tank temperature and setpoint"
                  description=${`Line chart of the ${w.title} tank temperature and its setpoint over the last ${r.label}.`}
                  .unit=${tempUnit(this.hass)}
                  .locale=${lc}
                  ?dark=${this._dark}
                  ?loading=${busy}
                  .start=${start}
                  .end=${end}
                  .series=${[
                    { key: "temp", label: "Tank", slot: 1, points: d?.temp ?? [] },
                    { key: "setpoint", label: "Setpoint", slot: 2, points: d?.setpoint ?? [], step: true },
                  ]}
                  .tableStep=${r.tableStep}
                  .format=${this._tempFmt}
                ></adlar-time-chart>`
              : missing("Tank temperature and setpoint")}
            <div class="charts two">
              ${e.energy_today
                ? html`<adlar-bar-chart
                    class="card"
                    heading="Energy per day"
                    description=${`Column chart of the ${w.title} energy use per day over the last ${this._days} days, in ${energyUnit}.`}
                    .unit=${energyUnit}
                    .locale=${lc}
                    ?dark=${this._dark}
                    ?loading=${busy}
                    .bars=${d?.energy ?? slots}
                    .format=${(v: number | null) => fmtNum(this.hass, v, 1, energyUnit)}
                  ></adlar-bar-chart>`
                : missing("Energy per day")}
              ${e.cost_today
                ? html`<adlar-bar-chart
                    class="card"
                    heading="Cost per day"
                    description=${`Column chart of the ${w.title} energy cost per day over the last ${this._days} days.`}
                    .unit=${this.hass.config.currency ?? ""}
                    .locale=${lc}
                    ?dark=${this._dark}
                    ?loading=${busy}
                    .bars=${d?.cost ?? slots}
                    .format=${(v: number | null) => fmtCost(this.hass, v)}
                  ></adlar-bar-chart>`
                : missing("Cost per day")}
            </div>
            ${this._noStatsNote([e.energy_today, e.cost_today], d?.noStats ?? [])}`}
    </section>`;
  }

  private async _resetAll(): Promise<void> {
    this.renderRoot.querySelector<HTMLDialogElement>("#confirm-reset-all")?.close();
    this._resetting = true;
    try {
      await resetLearning(this.hass, this.entryId);
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._resetting = false;
    }
  }

  private _unitOf(id: string | null | undefined, fallback: string): string {
    const u = id ? this.hass.states[id]?.attributes.unit_of_measurement : undefined;
    return typeof u === "string" && u ? u : fallback;
  }

  private _renderTrends(): TemplateResult {
    const e = this.status?.entities;
    const r = rangeOf(this._range);
    const h = this._hist;
    const start = h?.start ?? Date.now() - r.ms;
    const end = h?.end ?? Date.now();
    const lc = locale(this.hass);
    const unit = tempUnit(this.hass);
    const missing = (label: string) =>
      html`<div class="card"><h3>${label}</h3><p class="note muted">No sensor for this yet.</p></div>`;
    const error = this._errors["demand"] || this._errors["adjustment"] || this._errors["temps"];
    const errorNote = error
      ? html`<p class="note muted">History could not be loaded: ${error}</p>`
      : nothing;
    const hpSeries: ChartSeries[] = [];
    if (e?.flow_temp) hpSeries.push({ key: "flow", label: "Flow", slot: 2, points: h?.flow ?? [] });
    if (e?.return_temp) hpSeries.push({ key: "return", label: "Return", slot: 1, points: h?.ret ?? [] });
    if (e?.outdoor_temp) {
      hpSeries.push({ key: "outdoor", label: "Outdoor", slot: 3, points: h?.outdoor ?? [] });
    }
    return html`${errorNote}<div class="charts two">
      ${e?.demand
        ? html`<adlar-time-chart
            class="card"
            heading="House heat demand"
            description=${`Area chart of the house heat demand over the last ${r.label}, 0 to 100 percent.`}
            unit="%"
            .locale=${lc}
            ?dark=${this._dark}
            ?loading=${this._busy["demand"] ?? false}
            .start=${start}
            .end=${end}
            .series=${[{ key: "demand", label: "Demand", slot: 1, points: h?.demand ?? [], area: true }]}
            .domain=${[0, 100]}
            .tableStep=${r.tableStep}
            .format=${this._pctFmt}
          ></adlar-time-chart>`
        : missing("House heat demand")}
      ${e?.flow_adjustment
        ? html`<adlar-time-chart
            class="card"
            heading="Flow temperature adjustment"
            description=${`Step chart of the hub's adjustment to the heat pump flow setpoint over the last ${r.label}; above zero raises the flow temperature.`}
            .unit=${unit}
            .locale=${lc}
            ?dark=${this._dark}
            ?loading=${this._busy["adjustment"] ?? false}
            zeroLine
            .start=${start}
            .end=${end}
            .series=${[{ key: "adj", label: "Adjustment", slot: 1, points: h?.adjustment ?? [], step: true }]}
            .tableStep=${r.tableStep}
            .format=${this._tempFmt}
          ></adlar-time-chart>`
        : missing("Flow temperature adjustment")}
    </div>
    ${hpSeries.length
      ? html`<adlar-time-chart
          class="card"
          heading="Heat pump temperatures"
          description=${`Line chart of the heat pump ${hpSeries.map((s) => s.label.toLowerCase()).join(", ")} temperatures over the last ${r.label}.`}
          .unit=${unit}
          .locale=${lc}
          ?dark=${this._dark}
          ?loading=${this._busy["temps"] ?? false}
          .start=${start}
          .end=${end}
          .series=${hpSeries}
          .tableStep=${r.tableStep}
          .format=${this._tempFmt}
        ></adlar-time-chart>`
      : missing("Heat pump temperatures")}`;
  }

  private _renderDaily(): TemplateResult {
    const e = this.status?.entities;
    const d = this._daily;
    const lc = locale(this.hass);
    const slots = daySlots(this._days);
    const energyUnit = this._unitOf(e?.energy_today, "kWh");
    if (this._errors["daily"]) {
      return html`<p class="note muted">Daily totals could not be loaded: ${this._errors["daily"]}</p>`;
    }
    const missing = (label: string) =>
      html`<div class="card"><h3>${label}</h3><p class="note muted">No sensor for this yet.</p></div>`;
    return html`<div class="charts two">
      ${e?.energy_today
        ? html`<adlar-bar-chart
            class="card"
            heading="Energy per day"
            description=${`Column chart of the heat pump's energy use per day over the last ${this._days} days, in ${energyUnit}.`}
            .unit=${energyUnit}
            .locale=${lc}
            ?dark=${this._dark}
            ?loading=${this._busy["daily"] ?? false}
            .bars=${d?.energy ?? slots}
            .format=${(v: number | null) => fmtNum(this.hass, v, 1, energyUnit)}
          ></adlar-bar-chart>`
        : missing("Energy per day")}
      ${e?.cost_today
        ? html`<adlar-bar-chart
            class="card"
            heading="Cost per day"
            description=${`Column chart of the heat pump's energy cost per day over the last ${this._days} days.`}
            .unit=${this.hass.config.currency ?? ""}
            .locale=${lc}
            ?dark=${this._dark}
            ?loading=${this._busy["daily"] ?? false}
            .bars=${d?.cost ?? slots}
            .format=${(v: number | null) => fmtCost(this.hass, v)}
          ></adlar-bar-chart>`
        : missing("Cost per day")}
    </div>
    ${this._noStatsNote([e?.energy_today, e?.cost_today], this._noStats)}`;
  }

  private _renderCop(): TemplateResult {
    const c = this._cop;
    if (this._errors["cop"]) {
      return html`<p class="note muted">The COP could not be loaded: ${this._errors["cop"]}</p>`;
    }
    const cop = (f: CopFigures | undefined): string => fmtNum(this.hass, f?.cop, 2);
    const kwh = (v: number | null | undefined): string => fmtNum(this.hass, v, 1, "kWh");
    const system = c?.system;
    const showSystem = !!system && (system.devices.length > 1 || system.extra_power);
    const week = c?.windows["7d"];
    const byDay = new Map((c?.days ?? []).map((d) => [isoDayStart(d.date), d.cop]));
    const bars = daySlots(this._days).map((s) => ({ t: s.t, v: byDay.get(s.t) ?? null }));
    return html`<section class="card" aria-labelledby="cop-title">
        <h2 id="cop-title">Efficiency (COP)</h2>
        <dl class="tiles">
          ${COP_WINDOWS.map(
            (w) => html`<div><dt>Heat pump, ${w.label}</dt><dd>${cop(c?.windows[w.key])}</dd></div>`,
          )}
          ${c?.split
            ? html`<div><dt>Space heating, 7 days</dt><dd>${fmtNum(this.hass, week?.space_heating_cop, 2)}</dd></div>
                <div><dt>Hot water, 7 days</dt><dd>${fmtNum(this.hass, week?.hot_water_cop, 2)}</dd></div>`
            : nothing}
          ${showSystem
            ? COP_WINDOWS.map(
                (w) => html`<div><dt>System, ${w.label}</dt><dd>${cop(system?.windows[w.key])}</dd></div>`,
              )
            : nothing}
        </dl>
        <p class="note muted">
          Heat delivered divided by all electricity used, standby and defrost included (7 days:
          ${kwh(week?.heat_kwh)} heat, ${kwh(week?.electricity_kwh)} electricity, of which
          ${kwh(week?.standby_kwh)} standby). “—” means less than 0.1 kWh was measured.
          ${showSystem
            ? html`System: ${[...(system?.devices ?? []), ...(system?.extra_power ? ["extra power sensors"] : [])].join(", ")}.`
            : nothing}
        </p>
      </section>
      <adlar-bar-chart
        class="card"
        heading="COP per day"
        description=${`Column chart of the heat pump's COP per day (heat divided by electricity, standby included) over the last ${this._days} days.`}
        unit=""
        .locale=${locale(this.hass)}
        ?dark=${this._dark}
        ?loading=${this._busy["cop"] ?? false}
        .bars=${bars}
        .format=${(v: number | null) => fmtNum(this.hass, v, 2)}
      ></adlar-bar-chart>`;
  }

  private _renderRooms(): TemplateResult {
    const byId = new Map((this.status?.rooms ?? []).map((r) => [r.id, r]));
    return html`<section class="card" aria-labelledby="rooms-learn-title">
      <h2 id="rooms-learn-title">Rooms: learned heat-up rate</h2>
      ${this.config.rooms.length
        ? html`<div class="table-wrap" role="region" tabindex="0" aria-labelledby="rooms-caption">
            <table>
              <caption id="rooms-caption">
                How fast each room warms while calling for heat, and how its last pre-heat went.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Room</th>
                  <th scope="col" class="num">Heat-up rate</th>
                  <th scope="col">Confidence</th>
                  <th scope="col" class="num">Heat-ups</th>
                  <th scope="col">Last pre-heat</th>
                </tr>
              </thead>
              <tbody>
                ${this.config.rooms.map((room) => {
                  const rs = byId.get(room.id ?? "");
                  const l = rs?.learning ?? null;
                  const last = [...(rs?.accuracy ?? [])].sort(
                    (a, b) =>
                      (parseTime(b.change_at)?.getTime() ?? 0) - (parseTime(a.change_at)?.getTime() ?? 0),
                  )[0];
                  const href = `${this.basePath}/room/${encodeURIComponent(room.id ?? "")}/insights`;
                  return html`<tr>
                    <th scope="row">
                      <a href=${href} @click=${(e: MouseEvent) => this._nav(e, href)}>${rs?.name ?? room.name}</a>
                    </th>
                    <td class="num">${rateText(this.hass, l)}</td>
                    <td>${l ? CONFIDENCE[l.confidence]?.label ?? l.confidence : "—"}</td>
                    <td class="num">${l ? l.samples : "—"}</td>
                    <td>${last ? accuracyText(last) : "—"}</td>
                  </tr>`;
                })}
              </tbody>
            </table>
          </div>`
        : html`<p class="note muted">No rooms yet.</p>`}
      ${this.isAdmin && this.config.rooms.length
        ? html`<div class="row-actions">
            <button
              class="btn danger"
              type="button"
              ?disabled=${this._resetting}
              @click=${() =>
                this.renderRoot.querySelector<HTMLDialogElement>("#confirm-reset-all")?.showModal()}
            >
              ${this._resetting ? "Resetting…" : "Reset learning for all rooms"}
            </button>
          </div>
          <dialog id="confirm-reset-all" aria-labelledby="reset-all-title" aria-describedby="reset-all-desc">
            <h1 id="reset-all-title">Reset learning for all rooms?</h1>
            <p id="reset-all-desc">
              Every room's learned heat-up rate is forgotten; pre-heat uses the default rate until
              the rooms have been measured again.
            </p>
            <div class="actions">
              <button class="btn" type="button" autofocus @click=${() =>
                this.renderRoot.querySelector<HTMLDialogElement>("#confirm-reset-all")?.close()}>
                Cancel
              </button>
              <button class="btn danger" type="button" @click=${() => void this._resetAll()}>
                Reset all
              </button>
            </div>
          </dialog>`
        : nothing}
    </section>`;
  }

  protected override render(): TemplateResult {
    const e = this.status?.entities;
    const names = e
      ? Object.values(e)
          .filter((x): x is string => !!x)
          .map((id) => entityName(this.hass, id))
      : [];
    return html`
      <div class="page-head">
        ${icon(mdiChartLine)}
        <h2>Insights</h2>
      </div>
      ${this.status && !e
        ? html`<p class="note muted">The heating hub does not report its sensors yet.</p>`
        : nothing}
      <section aria-labelledby="trend-title" class="section">
        <div class="filters">
          <h2 id="trend-title" class="visually-hidden">Trends</h2>
          ${renderSegments("house-range", "Trends over the last", RANGES, this._range, (v) => (this._range = v))}
        </div>
        ${this._renderTrends()}
      </section>
      <section aria-labelledby="daily-title" class="section">
        <div class="filters">
          <h2 id="daily-title" class="visually-hidden">Daily totals</h2>
          ${renderSegments(
            "days",
            "Daily totals for the last",
            DAY_RANGES.map((d) => ({ value: d, label: `${d} days` })),
            this._days,
            (v) => (this._days = v),
          )}
        </div>
        ${this._renderDaily()}
        ${this._renderCop()}
      </section>
      ${(this.status?.water_heaters ?? []).map((w) => this._renderWaterHeater(w))}
      ${this._renderRooms()}
      ${names.length
        ? html`<p class="note muted">Data from Home Assistant's recorder: ${names.join(", ")}.</p>`
        : nothing}
    `;
  }

  static override styles = [
    sharedStyles,
    insightStyles,
    css`
      .section {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }
      .page-head .icon {
        color: var(--_fg2);
      }
    `,
  ];
}

if (!customElements.get("adlar-room-insights")) {
  customElements.define("adlar-room-insights", AdlarRoomInsights);
}
if (!customElements.get("adlar-hub-insights")) {
  customElements.define("adlar-hub-insights", AdlarHubInsights);
}
