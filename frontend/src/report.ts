// Weekly report view (/report): this week (or an earlier one) against the week before,
// from the integration's daily statistics (adlar_heatpump/hub/report).

import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { errorMessage, fetchReport } from "./api";
import "./chart";
import { isoDayStart as dayStart, type DayValue } from "./recorder";
import { sharedStyles } from "./styles";
import type {
  HomeAssistant,
  ReportDayRow,
  ReportMetrics,
  WaterHeaterMetrics,
  WeeklyReport,
} from "./types";
import { fmtCost, fmtNum, locale } from "./util";

const WEEKS = 8; // this week + 7 earlier ones (the backend keeps 60 days)

type Fmt = (v: number | null | undefined) => string;

interface MetricRow<T> {
  label: string;
  value: (m: T) => number | null | undefined;
  fmt: Fmt;
  /** Lower is better (shown in the change column). */
  lowerBetter?: boolean;
}

export class AdlarHubReport extends LitElement {
  declare hass: HomeAssistant;
  declare entryId: string;
  declare basePath: string;
  declare private _weeksBack: number;
  declare private _report: WeeklyReport | null;
  declare private _loading: boolean;
  declare private _error: string;

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    basePath: { attribute: false },
    _weeksBack: { state: true },
    _report: { state: true },
    _loading: { state: true },
    _error: { state: true },
  };

  private _seq = 0;

  constructor() {
    super();
    this.basePath = "";
    this._weeksBack = 0;
    this._report = null;
    this._loading = false;
    this._error = "";
  }

  override connectedCallback(): void {
    super.connectedCallback();
    if (this.hass && this.entryId) void this._load();
  }

  protected override willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("entryId") && this.entryId && this.hass) void this._load();
  }

  private async _load(): Promise<void> {
    const seq = ++this._seq;
    this._loading = true;
    this._error = "";
    try {
      const report = await fetchReport(this.hass, this.entryId, this._weeksBack);
      if (seq === this._seq) this._report = report;
    } catch (err) {
      if (seq === this._seq) this._error = errorMessage(err);
    } finally {
      if (seq === this._seq) this._loading = false;
    }
  }

  private _pickWeek(value: string): void {
    this._weeksBack = Number(value) || 0;
    void this._load();
  }

  private get _dark(): boolean {
    return this.hass.themes?.darkMode ?? false;
  }

  // ---- formatting ----

  private _date(iso: string, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" }): string {
    return new Intl.DateTimeFormat(locale(this.hass), opts).format(dayStart(iso));
  }

  private _weekLabel(n: number): string {
    const end = new Date();
    end.setHours(0, 0, 0, 0);
    end.setDate(end.getDate() - 7 * n);
    const start = new Date(end);
    start.setDate(end.getDate() - 6);
    const fmt = new Intl.DateTimeFormat(locale(this.hass), { day: "numeric", month: "short" });
    const range = `${fmt.format(start)} – ${fmt.format(end)}`;
    if (n === 0) return `Last 7 days (${range})`;
    return n === 1 ? `The 7 days before (${range})` : `${n} weeks back (${range})`;
  }

  private _num(digits: number, unit = ""): Fmt {
    return (v) => fmtNum(this.hass, v, digits, unit);
  }

  private _change<T>(row: MetricRow<T>, cur: T, prev: T): TemplateResult | string {
    const a = row.value(cur);
    const b = row.value(prev);
    if (a === null || a === undefined || b === null || b === undefined || b === 0) return "—";
    const pct = ((a - b) / Math.abs(b)) * 100;
    if (Math.abs(pct) < 0.5) return "No change";
    const better = row.lowerBetter ? pct < 0 : pct > 0;
    const text = `${pct > 0 ? "+" : "−"}${fmtNum(this.hass, Math.abs(pct), 0)} %`;
    return html`<span class=${better ? "better" : "worse"}>${text}</span>
      <span class="visually-hidden">${better ? "(better)" : "(worse)"}</span>`;
  }

  private _metricTable<T>(
    id: string,
    caption: string,
    rows: MetricRow<T>[],
    cur: T,
    prev: T,
  ): TemplateResult {
    return html`<div class="table-wrap" role="region" tabindex="0" aria-labelledby=${id}>
      <table>
        <caption id=${id}>${caption}</caption>
        <thead>
          <tr>
            <th scope="col">Metric</th>
            <th scope="col" class="num">This period</th>
            <th scope="col" class="num">Week before</th>
            <th scope="col" class="num">Change</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map(
            (r) => html`<tr>
              <th scope="row">${r.label}</th>
              <td class="num">${r.fmt(r.value(cur))}</td>
              <td class="num">${r.fmt(r.value(prev))}</td>
              <td class="num">${this._change(r, cur, prev)}</td>
            </tr>`,
          )}
        </tbody>
      </table>
    </div>`;
  }

  // ---- sections ----

  private _renderRecommendation(r: WeeklyReport): TemplateResult {
    const good = r.recommendation.key === "all_good";
    return html`<section class="card recommendation ${good ? "good" : ""}" aria-labelledby="rec-title">
      <h2 id="rec-title">${good ? "All good" : "Top recommendation"}</h2>
      <p>${r.recommendation.text}</p>
    </section>`;
  }

  private _renderHeatPump(r: WeeklyReport): TemplateResult {
    const ledger = r.current.cop_source === "ledger";
    const rows: MetricRow<ReportMetrics>[] = [
      {
        label: ledger ? "COP (heat ÷ electricity, incl. standby and defrost)" : "SCOP (energy-weighted)",
        value: (m) => m.scop,
        fmt: this._num(2),
      },
      ...(r.current.space_heating_cop != null || r.previous.space_heating_cop != null
        ? [
            { label: "Space heating COP", value: (m: ReportMetrics) => m.space_heating_cop, fmt: this._num(2) },
            { label: "Hot water COP", value: (m: ReportMetrics) => m.hot_water_cop, fmt: this._num(2) },
          ]
        : []),
      ...(r.current.system_cop != null || r.previous.system_cop != null
        ? [{ label: "System COP (all heat pumps)", value: (m: ReportMetrics) => m.system_cop, fmt: this._num(2) }]
        : []),
      ...(ledger
        ? [
            {
              label: "Standby electricity",
              value: (m: ReportMetrics) => m.standby_kwh,
              fmt: this._num(2, "kWh"),
              lowerBetter: true,
            },
          ]
        : []),
      { label: "Electricity", value: (m) => m.electricity_kwh, fmt: this._num(1, "kWh"), lowerBetter: true },
      { label: "Heat delivered", value: (m) => m.heat_kwh, fmt: this._num(1, "kWh") },
      { label: "Cost", value: (m) => m.cost, fmt: (v) => fmtCost(this.hass, v), lowerBetter: true },
      {
        label: "Cost per kWh of heat",
        value: (m) => m.cost_per_kwh_heat,
        fmt: (v) => (v === null || v === undefined ? "—" : fmtCost(this.hass, v)),
        lowerBetter: true,
      },
      { label: "Electricity in cheap hours", value: (m) => m.cheap_share_pct, fmt: this._num(0, "%") },
      { label: "Mean flow temperature (running)", value: (m) => m.flow, fmt: this._num(1, "°C"), lowerBetter: true },
      { label: "Mean return temperature (running)", value: (m) => m.return, fmt: this._num(1, "°C") },
      { label: "Mean outdoor temperature", value: (m) => m.outdoor, fmt: this._num(1, "°C") },
      { label: "Compressor starts per day", value: (m) => m.starts_per_day, fmt: this._num(1), lowerBetter: true },
      { label: "Median compressor run", value: (m) => m.median_run_min, fmt: this._num(0, "min") },
      { label: "Defrost", value: (m) => m.defrost_min, fmt: this._num(0, "min"), lowerBetter: true },
      {
        label: "Mean curve correction (adaptive integral)",
        value: (m) => m.mean_integral,
        fmt: (v) => (v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${fmtNum(this.hass, v, 2, "°C")}`),
      },
    ];
    return html`<section class="card" aria-labelledby="hp-title">
      <h2 id="hp-title">Heat pump</h2>
      ${this._metricTable("hp-caption", "Totals and averages, compared with the week before.", rows, r.current, r.previous)}
    </section>`;
  }

  private _bars(days: ReportDayRow[], pick: (d: ReportDayRow) => number | null | undefined): DayValue[] {
    return days.map((d) => ({ t: dayStart(d.date), v: pick(d) ?? null }));
  }

  private _renderDaily(r: WeeklyReport): TemplateResult {
    const lc = locale(this.hass);
    const charts: { heading: string; desc: string; unit: string; pick: (d: ReportDayRow) => number | null | undefined; fmt: Fmt }[] = [
      { heading: "Electricity per day", desc: "electricity use", unit: "kWh", pick: (d) => d.electricity_kwh, fmt: this._num(1, "kWh") },
      { heading: "COP per day", desc: "energy-weighted COP", unit: "", pick: (d) => d.cop, fmt: this._num(2) },
      { heading: "Compressor starts per day", desc: "compressor starts", unit: "", pick: (d) => d.starts, fmt: this._num(0) },
      { heading: "Mean outdoor temperature per day", desc: "mean outdoor temperature", unit: "°C", pick: (d) => d.outdoor, fmt: this._num(1, "°C") },
    ];
    return html`<section class="card" aria-labelledby="daily-title">
      <h2 id="daily-title">Per day</h2>
      <div class="charts">
        ${charts.map(
          (c) => html`<adlar-bar-chart
            heading=${c.heading}
            description=${`Column chart of the ${c.desc} per day from ${r.period.start} to ${r.period.end}.`}
            .unit=${c.unit}
            .locale=${lc}
            ?dark=${this._dark}
            .bars=${this._bars(r.days, c.pick)}
            .format=${(v: number | null) => c.fmt(v)}
          ></adlar-bar-chart>`,
        )}
      </div>
    </section>`;
  }

  private _renderRooms(r: WeeklyReport): TemplateResult | typeof nothing {
    if (!r.rooms.length) return nothing;
    const pct = this._num(0, "%");
    return html`<section class="card" aria-labelledby="comfort-title">
      <h2 id="comfort-title">Comfort</h2>
      <div class="table-wrap" role="region" tabindex="0" aria-labelledby="comfort-caption">
        <table>
          <caption id="comfort-caption">
            Share of the heated time each room was more than 0.5 °C below or more than 1 °C above its
            target.
          </caption>
          <thead>
            <tr>
              <th scope="col">Room</th>
              <th scope="col" class="num">Mean temperature</th>
              <th scope="col" class="num">Too cold</th>
              <th scope="col" class="num">Too cold, week before</th>
              <th scope="col" class="num">Too warm</th>
              <th scope="col" class="num">Heated hours</th>
            </tr>
          </thead>
          <tbody>
            ${r.rooms.map(
              (room) => html`<tr>
                <th scope="row">${room.name}</th>
                <td class="num">${fmtNum(this.hass, room.mean_temp, 1, "°C")}</td>
                <td class="num ${(room.cold_pct ?? 0) > 10 ? "worse" : ""}">${pct(room.cold_pct)}</td>
                <td class="num">${pct(room.previous_cold_pct)}</td>
                <td class="num">${pct(room.warm_pct)}</td>
                <td class="num">${fmtNum(this.hass, room.hours, 0)}</td>
              </tr>`,
            )}
          </tbody>
        </table>
      </div>
    </section>`;
  }

  private _renderCurve(r: WeeklyReport): TemplateResult {
    const when = new Intl.DateTimeFormat(locale(this.hass), { weekday: "short", day: "numeric", month: "short" });
    const pair = (c: { atMinus15: number; atPlus15: number }): string =>
      `${fmtNum(this.hass, c.atMinus15, 1)} / ${fmtNum(this.hass, c.atPlus15, 1)} °C`;
    return html`<section class="card" aria-labelledby="curve-title">
      <h2 id="curve-title">Heating curve</h2>
      ${r.curve_changes.length
        ? html`<div class="table-wrap" role="region" tabindex="0" aria-labelledby="curve-caption">
            <table>
              <caption id="curve-caption">
                Changes by the self-tuning heating curve (water temperature at −15 / +15 °C outdoor).
              </caption>
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col" class="num">From</th>
                  <th scope="col" class="num">To</th>
                  <th scope="col">Why</th>
                </tr>
              </thead>
              <tbody>
                ${r.curve_changes.map(
                  (c) => html`<tr>
                    <th scope="row">${when.format(new Date(c.at))}</th>
                    <td class="num">${pair(c.from)}</td>
                    <td class="num">${pair(c.to)}</td>
                    <td class="wrap">${c.reason}</td>
                  </tr>`,
                )}
              </tbody>
            </table>
          </div>`
        : html`<p class="muted">
            No heating curve changes in this period. The self-tuning heating curve is an adaptive
            control option of the heat pump.
          </p>`}
    </section>`;
  }

  private _renderWaterHeaters(r: WeeklyReport): TemplateResult[] {
    const rows: MetricRow<WaterHeaterMetrics>[] = [
      { label: "Electricity", value: (m) => m.electricity_kwh, fmt: this._num(1, "kWh"), lowerBetter: true },
      { label: "Hot water heat", value: (m) => m.heat_kwh, fmt: this._num(1, "kWh") },
      { label: "Hot water COP (accepted cycles)", value: (m) => m.hot_water_cop, fmt: this._num(2) },
      {
        label: "COP incl. standby and rejected cycles",
        value: (m) => m.ledger_cop,
        fmt: this._num(2),
      },
      { label: "Heating cycles", value: (m) => m.cycles, fmt: this._num(0) },
      { label: "Electric heater", value: (m) => m.heater_kwh, fmt: this._num(1, "kWh"), lowerBetter: true },
      { label: "Heater share of electricity", value: (m) => m.heater_share_pct, fmt: this._num(0, "%"), lowerBetter: true },
      { label: "Cost", value: (m) => m.cost, fmt: (v) => fmtCost(this.hass, v), lowerBetter: true },
    ];
    return r.water_heaters.map(
      (w, i) => html`<section class="card" aria-labelledby=${`wh-title-${i}`}>
        <h2 id=${`wh-title-${i}`}>${w.title}</h2>
        ${this._metricTable(`wh-caption-${i}`, "Hot water, compared with the week before.", rows, w.current, w.previous)}
      </section>`,
    );
  }

  protected override render(): TemplateResult {
    const r = this._report;
    return html`
      <section class="card head" aria-labelledby="report-title">
        <div class="head-row">
          <h2 id="report-title">Weekly report</h2>
          <div class="field">
            <label for="report-week">Period</label>
            <select id="report-week" @change=${(e: Event) => this._pickWeek((e.target as HTMLSelectElement).value)}>
              ${Array.from({ length: WEEKS }, (_, n) => html`<option value=${n} ?selected=${n === this._weeksBack}>${this._weekLabel(n)}</option>`)}
            </select>
          </div>
        </div>
        <p class="muted" role="status">
          ${this._loading
            ? "Loading…"
            : r
              ? `${this._date(r.period.start)} – ${this._date(r.period.end)}${r.period.partial ? " (today so far)" : ""}, compared with ${this._date(r.period.previous_start)} – ${this._date(r.period.previous_end)}.`
              : ""}
        </p>
        ${this._error ? html`<p class="error-text" role="alert">${this._error}</p>` : nothing}
      </section>
      ${r
        ? r.has_data
          ? html`${this._renderRecommendation(r)} ${this._renderHeatPump(r)} ${this._renderDaily(r)}
            ${this._renderRooms(r)} ${this._renderCurve(r)} ${this._renderWaterHeaters(r)}`
          : html`<section class="card">
              <p class="muted">
                No statistics for this period yet. They are recorded every minute from version
                0.10.0 on; the first report fills during the first week.
              </p>
            </section>
            ${this._renderWaterHeaters(r)}`
        : nothing}
    `;
  }

  static override styles = [
    sharedStyles,
    css`
      :host {
        display: flex;
        flex-direction: column;
        gap: 16px;
        container-type: inline-size;
      }
      h2 {
        font-size: 1.25rem;
        margin: 0 0 8px;
      }
      .head-row {
        display: flex;
        flex-wrap: wrap;
        align-items: end;
        justify-content: space-between;
        gap: 8px 16px;
      }
      .head p {
        margin: 8px 0 0;
      }
      .recommendation {
        border-inline-start: 4px solid var(--warning-color, #ffa600);
      }
      .recommendation.good {
        border-inline-start-color: var(--success-color, #43a047);
      }
      .recommendation p {
        margin: 0;
      }
      .charts {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr));
        gap: 16px;
      }
      .table-wrap {
        overflow: auto;
        border: 1px solid var(--_divider);
        border-radius: 8px;
      }
      .table-wrap:focus-visible {
        outline: 3px solid var(--_focus);
        outline-offset: 2px;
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
      td.wrap {
        white-space: normal;
        min-inline-size: 16rem;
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
      .better {
        color: var(--success-color, #2e7d32);
      }
      .worse {
        color: var(--error-color, #c62828);
      }
    `,
  ];
}

if (!customElements.get("adlar-hub-report")) {
  customElements.define("adlar-hub-report", AdlarHubReport);
}

declare global {
  interface HTMLElementTagNameMap {
    "adlar-hub-report": AdlarHubReport;
  }
}
