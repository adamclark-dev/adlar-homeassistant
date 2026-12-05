import { LitElement, css, html, nothing, type TemplateResult } from "lit";
import { errorMessage, saveSettings, setAreaExcluded, syncAreas } from "./api";
import { renderSwitch, watchHaElements, type EntityFilter } from "./controls";
import { sharedStyles } from "./styles";
import type {
  AreaStatus,
  Day,
  DhwScheduleMode,
  FlowControl,
  HomeAssistant,
  HubConfig,
  HubSettings,
  HubStatus,
  OverrideDuration,
  ReportDay,
  TrvStrategy,
} from "./types";
import { fireEvent } from "./util";

const REPORT_DAYS: { value: ReportDay; label: string }[] = [
  { value: "mon", label: "Monday" },
  { value: "tue", label: "Tuesday" },
  { value: "wed", label: "Wednesday" },
  { value: "thu", label: "Thursday" },
  { value: "fri", label: "Friday" },
  { value: "sat", label: "Saturday" },
  { value: "sun", label: "Sunday" },
];

type NumberKey = {
  [K in keyof HubSettings]: HubSettings[K] extends number ? K : never;
}[keyof HubSettings];

interface NumberField {
  key: NumberKey;
  label: string;
  unit: string;
  min: number;
  max: number;
  step: number;
  help: string;
}

const FLOW_MODES: { value: FlowControl; label: string; help: string }[] = [
  {
    value: "valve_led",
    label: "Valve-led",
    help: "Raises the flow temperature when the most-open valve is fully open and its room is still cold; lowers it when all valves throttle. Needs valve position from the TRVs.",
  },
  {
    value: "deficit",
    label: "Room deficit",
    help: "Uses how far the rooms are below target (weighted) with the existing adaptive control. For TRVs that do not report a valve position.",
  },
  {
    value: "off",
    label: "Off",
    help: "The hub only drives the radiator valves; the heat pump setpoint is left alone.",
  },
];

const TRV_STRATEGIES: { value: TrvStrategy; label: string; help: string }[] = [
  {
    value: "regulate",
    label: "Regulate",
    help: "The radiator valves regulate each room on its target (they close as the room reaches it).",
  },
  {
    value: "limiter",
    label: "Limiter (recommended for heat pumps)",
    help: "Radiator valves stay open and only close when a room is warmer than its target by the offset; the heat pump's water temperature keeps the house warm.",
  },
];

const TRV_FIELDS: NumberField[] = [
  { key: "trv_limiter_offset_c", label: "Limiter offset", unit: "°C", min: 0.5, max: 4, step: 0.5, help: "Limiter: the valves close only this far above the room's target." },
];

const DHW_SCHEDULES: { value: DhwScheduleMode; label: string; help: string }[] = [
  {
    value: "off",
    label: "Off",
    help: "The hub leaves the hot water heat pump alone.",
  },
  {
    value: "cheap",
    label: "Heat in cheap periods",
    help: "The hub switches the Fjord's heat pump on at the start of every cheap period (including Octopus dispatches) and off at its end. A change you make on the unit is respected until the next period.",
  },
];

const DHW_FIELDS: NumberField[] = [
  { key: "dhw_target_c", label: "Hot water target", unit: "°C", min: 40, max: 60, step: 1, help: "Tank temperature in cheap periods." },
  { key: "dhw_topup_below_c", label: "Top up below", unit: "°C", min: 0, max: 45, step: 1, help: "0 = off. Otherwise 25–45: outside cheap periods, a tank below this is heated with the heat pump only, to 5 °C above it." },
  { key: "dhw_legionella_c", label: "Legionella temperature", unit: "°C", min: 55, max: 65, step: 1, help: "Reached with the heat pump and the electric heater (the heat pump goes up to 63 °C)." },
];

const PRESENCE_FILTER: EntityFilter[] = [
  { domain: "person" },
  { domain: "device_tracker" },
  { domain: "binary_sensor", device_class: ["occupancy", "presence"] },
];

const OVERRIDE_DURATIONS: { value: OverrideDuration; label: string }[] = [
  { value: "next_change", label: "Until the next schedule change (2 hours without a schedule)" },
  { value: "2h", label: "2 hours" },
  { value: "4h", label: "4 hours" },
  { value: "permanent", label: "Until cleared" },
];

const AWAY_FIELDS: NumberField[] = [
  { key: "away_temp", label: "Away temperature", unit: "°C", min: 5, max: 30, step: 0.5, help: "Target for rooms that follow presence while nobody is home." },
  { key: "away_delay_min", label: "Away delay", unit: "min", min: 0, max: 1440, step: 1, help: "Everyone must be gone this long before the house counts as away." },
];

const HOLIDAY_FIELDS: NumberField[] = [
  { key: "holiday_temp", label: "Holiday temperature", unit: "°C", min: 5, max: 30, step: 0.5, help: "Frost protection target for all rooms while holiday mode is on." },
];

const PREHEAT_FIELDS: NumberField[] = [
  { key: "max_preheat_min", label: "Longest pre-heat", unit: "min", min: 0, max: 360, step: 5, help: "Never start heating earlier than this before a comfort period." },
];

const PRICE_FIELDS: NumberField[] = [
  { key: "price_preheat_c", label: "Cheap-hour boost", unit: "°C", min: 0, max: 2, step: 0.1, help: "Extra °C stored in the house during cheap hours (rooms in comfort or pre-heat). 1.0–1.5 °C suits heavy, well-insulated houses." },
  { key: "price_setback_c", label: "Expensive-hour setback", unit: "°C", min: 0, max: 5, step: 0.1, help: "Taken off rooms in eco or away during expensive hours (never below 12 °C or the holiday temperature)." },
  { key: "price_comfort_dip_c", label: "Comfort dip in expensive hours", unit: "°C", min: 0, max: 1, step: 0.1, help: "Let comfort rooms drop by up to this much in expensive hours (never below their eco temperature, never during boost or pre-heat). Default 0: comfort is never reduced." },
];

const CYCLE_GUARD_FIELDS: NumberField[] = [
  { key: "cycle_guard_max_off_min", label: "Longest hold", unit: "min", min: 10, max: 240, step: 5, help: "Heating resumes after this at the latest." },
];

const HEAT_OFF_FIELDS: NumberField[] = [
  { key: "heat_off_margin_c", label: "Switch-off margin", unit: "°C", min: 0.2, max: 2, step: 0.1, help: "Every room with a temperature must be at least this much above its target." },
  { key: "heat_off_delay_min", label: "Switch-off delay", unit: "min", min: 5, max: 240, step: 5, help: "…continuously for this long before heating switches off." },
  { key: "heat_off_outdoor_c", label: "No heating above outdoor", unit: "°C", min: 10, max: 25, step: 0.5, help: "At or above this outdoor temperature heating switches off once no room calls for heat." },
];

const GROUPS: { title: string; fields: NumberField[] }[] = [
  {
    title: "Flow temperature",
    fields: [
      { key: "valve_target_pct", label: "Valve target", unit: "%", min: 30, max: 100, step: 1, help: "Aim to keep the most-open calling valve around this opening." },
      { key: "flow_step_c", label: "Flow step", unit: "°C", min: 0.1, max: 5, step: 0.1, help: "Largest setpoint change per control step." },
      { key: "control_interval_min", label: "Control interval", unit: "min", min: 1, max: 60, step: 1, help: "How often the flow temperature is re-evaluated." },
    ],
  },
  {
    title: "Heat pump protection",
    fields: [
      { key: "min_run_min", label: "Minimum run time", unit: "min", min: 0, max: 180, step: 1, help: "Never switch heating off sooner than this after it started." },
      { key: "min_off_min", label: "Minimum off time", unit: "min", min: 0, max: 180, step: 1, help: "Never switch heating back on sooner than this after it stopped." },
    ],
  },
  {
    title: "Windows",
    fields: [
      { key: "window_open_delay_s", label: "Window open delay", unit: "s", min: 0, max: 3600, step: 1, help: "A window must stay open this long before the room's valves close." },
      { key: "window_close_delay_s", label: "Window close delay", unit: "s", min: 0, max: 3600, step: 1, help: "Wait this long after the window closes before heating resumes." },
    ],
  },
  {
    title: "Boost",
    fields: [
      { key: "boost_minutes", label: "Boost length", unit: "min", min: 5, max: 480, step: 5, help: "How long the Boost button lasts." },
      { key: "boost_delta_c", label: "Boost increase", unit: "°C", min: 0.5, max: 5, step: 0.5, help: "Added to the room's target during a boost." },
    ],
  },
];

export class AdlarHubSettings extends LitElement {
  declare hass: HomeAssistant;
  declare entryId: string;
  declare config: HubConfig;
  declare status: HubStatus | null;
  declare isAdmin: boolean;
  declare basePath: string;
  declare private _draft: HubSettings | null;
  declare private _saving: boolean;
  declare private _message: string;
  /** An areas/sync or areas/exclude call is running. */
  declare private _areaBusy: boolean;
  declare private _areaMessage: string;

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    config: { attribute: false },
    status: { attribute: false },
    isAdmin: { attribute: false },
    basePath: { attribute: false },
    _draft: { state: true },
    _saving: { state: true },
    _message: { state: true },
    _areaBusy: { state: true },
    _areaMessage: { state: true },
  };

  constructor() {
    super();
    this.status = null;
    this.isAdmin = false;
    this.basePath = "";
    this._draft = null;
    this._saving = false;
    this._message = "";
    this._areaBusy = false;
    this._areaMessage = "";
    watchHaElements(this);
  }

  private async _syncAreas(): Promise<void> {
    this._areaBusy = true;
    this._areaMessage = "";
    try {
      const res = await syncAreas(this.hass, this.entryId);
      const parts: string[] = [];
      if (res.created.length) parts.push(`${res.created.length} room${res.created.length > 1 ? "s" : ""} created`);
      if (res.removed.length) parts.push(`${res.removed.length} room${res.removed.length > 1 ? "s" : ""} removed`);
      this._areaMessage = parts.length ? `Synced: ${parts.join(", ")}.` : "Rooms are up to date with the areas.";
      fireEvent(this, "config-changed", { config: res.config });
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._areaBusy = false;
    }
  }

  private async _setExcluded(area: AreaStatus, excluded: boolean): Promise<void> {
    this._areaBusy = true;
    this._areaMessage = "";
    try {
      const config = await setAreaExcluded(this.hass, this.entryId, area.area_id, excluded);
      this._areaMessage = excluded
        ? `${area.name} is no longer managed.`
        : `${area.name} is managed again.`;
      fireEvent(this, "config-changed", { config });
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._areaBusy = false;
    }
  }

  private _renderAreas(): TemplateResult {
    const autoOn = this.config.settings.auto_rooms;
    const areas = this.status?.areas ?? [];
    const disabled = !this.isAdmin || this._areaBusy;
    const rooms = new Map(this.config.rooms.map((r) => [r.id ?? "", r]));
    return html`<section class="areas" aria-labelledby="areas-head">
      <div class="areas-top">
        <h3 id="areas-head">Areas</h3>
        <button
          class="btn"
          type="button"
          ?disabled=${disabled || !autoOn}
          @click=${this._syncAreas}
        >
          ${this._areaBusy ? "Working…" : "Sync now"}
        </button>
      </div>
      ${autoOn
        ? nothing
        : html`<p class="hint">Switch on and save the setting above to sync rooms with areas.</p>`}
      ${areas.length
        ? html`<ul class="area-list">
            ${areas.map((a) => {
              const room = a.room_id ? rooms.get(a.room_id) : undefined;
              const href = room ? `${this.basePath}/room/${encodeURIComponent(a.room_id ?? "")}` : "";
              const managedByArea = room !== undefined && (room.follow_area || room.auto_created);
              return html`<li>
                <div class="area-name">
                  <span class="label">${a.name}</span>
                  <span class="hint">
                    ${a.trv_count === 1 ? "1 radiator valve" : `${a.trv_count} radiator valves`}
                  </span>
                </div>
                <div class="area-state">
                  ${a.excluded
                    ? html`<span class="muted">Not managed</span>
                        <button
                          class="btn"
                          type="button"
                          ?disabled=${disabled}
                          @click=${() => this._setExcluded(a, false)}
                        >
                          Manage again
                        </button>`
                    : html`${room
                          ? html`<a
                              href=${href}
                              @click=${(e: MouseEvent) => {
                                if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                                e.preventDefault();
                                fireEvent(this, "hub-navigate", { path: href });
                              }}
                              >${room.name}</a
                            >`
                          : html`<span class="muted">No room yet</span>`}
                        ${managedByArea || !room
                          ? html`<button
                              class="btn"
                              type="button"
                              ?disabled=${disabled}
                              @click=${() => this._setExcluded(a, true)}
                            >
                              Don't manage
                            </button>`
                          : nothing}`}
                </div>
              </li>`;
            })}
          </ul>`
        : html`<p class="hint">
            No areas with radiator valves found. Put your radiator valves (TRVs) in Home Assistant
            areas.
          </p>`}
      <p role="status" class="muted">${this._areaMessage}</p>
    </section>`;
  }

  private get _settings(): HubSettings {
    return this._draft ?? this.config.settings;
  }

  private _set<K extends keyof HubSettings>(key: K, value: HubSettings[K]): void {
    this._draft = { ...this._settings, [key]: value };
    this._message = "";
  }

  private async _submit(e: SubmitEvent): Promise<void> {
    e.preventDefault();
    const form = e.target as HTMLFormElement;
    if (!form.checkValidity()) {
      form.reportValidity();
      form.querySelector<HTMLElement>(":invalid")?.focus();
      return;
    }
    this._saving = true;
    try {
      const config = await saveSettings(this.hass, this.entryId, this._settings);
      this._draft = null;
      this._message = "Settings saved.";
      fireEvent(this, "config-changed", { config });
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._saving = false;
    }
  }

  /** Octopus Intelligent dispatch entity: auto / none / a binary_sensor (0.12.0). */
  private _renderDispatch(): TemplateResult {
    const s = this._settings;
    const states = this.hass.states;
    const candidates = Object.keys(states)
      .filter(
        (id) =>
          id.startsWith("binary_sensor.") &&
          (id.endsWith("_intelligent_dispatching") ||
            states[id]?.attributes?.["planned_dispatches"] !== undefined),
      )
      .sort();
    const custom = s.dispatch_entity !== "" && s.dispatch_entity !== "none";
    if (custom && !candidates.includes(s.dispatch_entity)) {
      candidates.unshift(s.dispatch_entity); // keep a configured entity that is missing right now
    }
    const found = this.status?.price?.dispatch_entity ?? null;
    const help =
      s.dispatch_entity === ""
        ? found
          ? `Found ${found}.`
          : "No Octopus Intelligent dispatching entity found (needs the Octopus Energy integration)."
        : s.dispatch_entity === "none"
          ? "Dispatches are ignored."
          : "";
    return html`<div class="field dispatch">
      <label for="s-dispatch-entity">Octopus Intelligent dispatch</label>
      <select
        id="s-dispatch-entity"
        aria-describedby="s-dispatch-entity-help"
        @change=${(e: Event) => this._set("dispatch_entity", (e.target as HTMLSelectElement).value)}
      >
        <option value="" ?selected=${s.dispatch_entity === ""}>Automatic</option>
        <option value="none" ?selected=${s.dispatch_entity === "none"}>None</option>
        ${candidates.map(
          (id) =>
            html`<option value=${id} ?selected=${s.dispatch_entity === id}>${id}</option>`,
        )}
      </select>
      <span id="s-dispatch-entity-help" class="hint">
        While Octopus gives your car charger an extra cheap slot, the whole house pays the cheap
        rate: the hub treats it as a cheap period and plans pre-heat around planned dispatches.
        ${help}
      </span>
    </div>`;
  }

  /** Charging entity a dispatch needs: auto / none / a binary_sensor (0.13.0). */
  private _renderCharging(): TemplateResult {
    const s = this._settings;
    const states = this.hass.states;
    const candidates = Object.keys(states)
      .filter(
        (id) =>
          id.startsWith("binary_sensor.") &&
          states[id]?.attributes?.["device_class"] === "battery_charging",
      )
      .sort();
    const value = s.dispatch_charging_entity;
    const custom = value !== "" && value !== "none";
    if (custom && !candidates.includes(value)) {
      candidates.unshift(value); // keep a configured entity that is missing right now
    }
    const found = this.status?.price?.charging_entity ?? null;
    const help =
      value === ""
        ? found
          ? `Found ${found}.`
          : "No car charger found: dispatches count without it."
        : value === "none"
          ? "Dispatches count without a charger check."
          : "";
    return html`<div class="field dispatch">
      <label for="s-charging-entity">Car charging</label>
      <select
        id="s-charging-entity"
        name="dispatch_charging_entity"
        aria-describedby="s-charging-entity-help"
        @change=${(e: Event) =>
          this._set("dispatch_charging_entity", (e.target as HTMLSelectElement).value)}
      >
        <option value="" ?selected=${value === ""}>Automatic</option>
        <option value="none" ?selected=${value === "none"}>None (don't check)</option>
        ${candidates.map(
          (id) => html`<option value=${id} ?selected=${value === id}>${id}</option>`,
        )}
      </select>
      <span id="s-charging-entity-help" class="hint">
        Octopus bills a dispatch at the cheap rate only while the car really charges, and never a
        bump or boost charge: the hub counts a dispatch only while this entity is on (automatic:
        your Tesla Wall Connector or the single charging sensor). ${help}
      </span>
    </div>`;
  }

  /** Fjord hot water schedule (0.13.0); only shown when a Fjord is set up. */
  private _renderHotWater(): TemplateResult | typeof nothing {
    if (!(this.status?.water_heaters ?? []).length) return nothing;
    const s = this._settings;
    const disabled = !this.isAdmin || this._saving;
    return html`<fieldset>
      <legend>Hot water</legend>
      ${DHW_SCHEDULES.map(
        (m) => html`<div class="radio">
          <input
            id=${`dhw-${m.value}`}
            type="radio"
            name="dhw_schedule"
            value=${m.value}
            .checked=${s.dhw_schedule === m.value}
            aria-describedby=${`dhw-${m.value}-help`}
            @change=${() => this._set("dhw_schedule", m.value)}
          />
          <div>
            <label for=${`dhw-${m.value}`}>${m.label}</label>
            <p id=${`dhw-${m.value}-help`} class="hint">${m.help}</p>
          </div>
        </div>`,
      )}
      <p class="banner" role="note">
        Turn off any automations that switch the Fjord heat pump, or they will fight this schedule.
      </p>
      <div class="grid">${DHW_FIELDS.map((f) => this._renderNumber(f))}</div>
      <div class="toggle">
        <span id="dhw-heater-label">Also use the electric heater in cheap periods</span>
        ${renderSwitch({
          id: "dhw-heater",
          checked: s.dhw_allow_heater,
          disabled,
          labelledby: "dhw-heater-label",
          onChange: (checked) => this._set("dhw_allow_heater", checked),
        })}
      </div>
      <div class="toggle">
        <span id="dhw-legionella-label">Weekly legionella heat-up</span>
        ${renderSwitch({
          id: "dhw-legionella",
          checked: s.dhw_legionella,
          disabled,
          labelledby: "dhw-legionella-label",
          onChange: (checked) => this._set("dhw_legionella", checked),
        })}
      </div>
      <p class="hint">
        In the first cheap period that starts on this day the tank is heated to the legionella
        temperature with the heat pump and the electric heater. The Fjord's own disinfection
        program is never started or stopped by the hub.
      </p>
      <div class="field">
        <label for="s-dhw-legionella-day">Legionella day</label>
        <select
          id="s-dhw-legionella-day"
          name="dhw_legionella_day"
          @change=${(e: Event) =>
            this._set("dhw_legionella_day", (e.target as HTMLSelectElement).value as Day)}
        >
          ${REPORT_DAYS.map(
            (d) =>
              html`<option value=${d.value} ?selected=${s.dhw_legionella_day === d.value}>
                ${d.label}
              </option>`,
          )}
        </select>
      </div>
    </fieldset>`;
  }

  /** Weekly report delivery: target, day and local time (0.10.0). */
  private _renderReportDelivery(): TemplateResult {
    const s = this._settings;
    const notify = Object.keys(this.hass.services?.["notify"] ?? {})
      .sort()
      .map((name) => `notify.${name}`);
    if (s.report_notify.startsWith("notify.") && !notify.includes(s.report_notify)) {
      notify.unshift(s.report_notify); // keep a configured action that is not loaded right now
    }
    return html`<fieldset>
      <legend>Weekly report</legend>
      <p class="hint">
        Every week a short summary (efficiency, cost, comfort and one recommendation) with a link
        to the Report tab. The event <code>weekly_report</code> fires either way.
      </p>
      <div class="grid">
        <div class="field">
          <label for="s-report-notify">Send to</label>
          <select
            id="s-report-notify"
            @change=${(e: Event) => this._set("report_notify", (e.target as HTMLSelectElement).value)}
          >
            <option value="" ?selected=${s.report_notify === ""}>Nobody (report tab only)</option>
            <option value="persistent" ?selected=${s.report_notify === "persistent"}>
              Home Assistant notification
            </option>
            ${notify.map(
              (target) =>
                html`<option value=${target} ?selected=${s.report_notify === target}>${target}</option>`,
            )}
          </select>
        </div>
        <div class="field">
          <label for="s-report-day">Day</label>
          <select
            id="s-report-day"
            @change=${(e: Event) =>
              this._set("report_day", (e.target as HTMLSelectElement).value as ReportDay)}
          >
            ${REPORT_DAYS.map(
              (d) => html`<option value=${d.value} ?selected=${s.report_day === d.value}>${d.label}</option>`,
            )}
          </select>
        </div>
        <div class="field">
          <label for="s-report-time">Time</label>
          <input
            id="s-report-time"
            type="time"
            required
            .value=${s.report_time}
            @change=${(e: Event) => this._set("report_time", (e.target as HTMLInputElement).value)}
          />
        </div>
      </div>
    </fieldset>`;
  }

  private _renderNumber(f: NumberField): TemplateResult {
    const id = `s-${f.key}`;
    return html`<div class="field">
      <label for=${id}>${f.label} <span class="muted">(${f.unit})</span></label>
      <input
        id=${id}
        name=${f.key}
        type="number"
        inputmode="decimal"
        required
        min=${f.min}
        max=${f.max}
        step=${f.step}
        .value=${String(this._settings[f.key])}
        aria-describedby=${`${id}-help`}
        @input=${(e: Event) => {
          const input = e.target as HTMLInputElement;
          if (input.value !== "" && !Number.isNaN(input.valueAsNumber)) {
            this._set(f.key, input.valueAsNumber);
          }
        }}
      />
      <span id=${`${id}-help`} class="hint">${f.help}</span>
    </div>`;
  }

  protected override render(): TemplateResult {
    const s = this._settings;
    return html`<form class="card" aria-labelledby="settings-title" @submit=${this._submit} novalidate>
      <h2 id="settings-title">Settings</h2>
      ${this.isAdmin
        ? nothing
        : html`<p class="banner" role="note">Only administrators can change these settings.</p>`}
      <fieldset class="plain" ?disabled=${!this.isAdmin || this._saving}>
        <fieldset>
          <legend>Rooms from areas</legend>
          <div class="toggle">
            <span id="auto-rooms-label">Create rooms from areas automatically</span>
            ${renderSwitch({
              id: "auto-rooms",
              checked: s.auto_rooms,
              disabled: !this.isAdmin || this._saving,
              labelledby: "auto-rooms-label",
              onChange: (checked) => this._set("auto_rooms", checked),
            })}
          </div>
          <p class="hint">
            Every Home Assistant area with a radiator valve (TRV) becomes a room. Its valves,
            temperature and window sensors come from the area and stay in sync when you move devices
            between areas. Temperatures, mode and schedule stay yours. Deleting such a room marks its
            area "Don't manage". Switching this off keeps the existing rooms as they are.
          </p>
          ${this._renderAreas()}
        </fieldset>

        <fieldset>
          <legend>Flow control</legend>
          ${FLOW_MODES.map(
            (m) => html`<div class="radio">
              <input
                id=${`fc-${m.value}`}
                type="radio"
                name="flow_control"
                value=${m.value}
                .checked=${s.flow_control === m.value}
                aria-describedby=${`fc-${m.value}-help`}
                @change=${() => this._set("flow_control", m.value)}
              />
              <div>
                <label for=${`fc-${m.value}`}>${m.label}</label>
                <p id=${`fc-${m.value}-help`} class="hint">${m.help}</p>
              </div>
            </div>`,
          )}
        </fieldset>

        <fieldset>
          <legend>Radiator valves</legend>
          ${TRV_STRATEGIES.map(
            (m) => html`<div class="radio">
              <input
                id=${`trv-${m.value}`}
                type="radio"
                name="trv_strategy"
                value=${m.value}
                .checked=${s.trv_strategy === m.value}
                aria-describedby=${`trv-${m.value}-help`}
                @change=${() => this._set("trv_strategy", m.value)}
              />
              <div>
                <label for=${`trv-${m.value}`}>${m.label}</label>
                <p id=${`trv-${m.value}-help`} class="hint">${m.help}</p>
              </div>
            </div>`,
          )}
          <div class="grid">${TRV_FIELDS.map((f) => this._renderNumber(f))}</div>
        </fieldset>

        ${GROUPS.map(
          (g) => html`<fieldset>
            <legend>${g.title}</legend>
            <div class="grid">${g.fields.map((f) => this._renderNumber(f))}</div>
          </fieldset>`,
        )}

        <fieldset>
          <legend>Switching heating off</legend>
          <div class="toggle">
            <span id="heat-off-satisfied-label">Switch heating off as soon as rooms reach target</span>
            ${renderSwitch({
              id: "heat-off-satisfied",
              checked: s.heat_off_when_satisfied,
              disabled: !this.isAdmin || this._saving,
              labelledby: "heat-off-satisfied-label",
              onChange: (checked) => this._set("heat_off_when_satisfied", checked),
            })}
          </div>
          <p class="hint">
            Off (recommended for heat pumps): heating keeps running at low power and only switches
            off when every room is warm by the margin below for the delay, or it is warm outside.
          </p>
          <div class="grid">${HEAT_OFF_FIELDS.map((f) => this._renderNumber(f))}</div>
        </fieldset>

        <fieldset>
          <legend>Fewer short cycles</legend>
          <div class="toggle">
            <span id="cycle-guard-label">Cycle guard</span>
            ${renderSwitch({
              id: "cycle-guard",
              checked: s.cycle_guard,
              disabled: !this.isAdmin || this._saving,
              labelledby: "cycle-guard-label",
              onChange: (checked) => this._set("cycle_guard", checked),
            })}
          </div>
          <p class="hint">
            After three compressor runs in a row shorter than the minimum run time, while every
            room is within 0.3 °C of its target, space heating stays off at the end of the next run
            until a room drops 0.3 °C below its target. The rooms coast on the house's warmth and
            the compressor runs longer, fewer times. Never during boost or pre-heat.
          </p>
          <div class="grid">${CYCLE_GUARD_FIELDS.map((f) => this._renderNumber(f))}</div>
        </fieldset>

        <fieldset>
          <legend>Presence</legend>
          <adlar-picker
            kind="entity"
            label="Presence entities"
            helper="People, device trackers or occupancy sensors. Someone is home when any of them is home or on (unavailable counts as home). Leave empty to switch presence off."
            multiple
            .hass=${this.hass}
            .value=${s.presence_entities}
            .filters=${PRESENCE_FILTER}
            ?disabled=${!this.isAdmin || this._saving}
            @value-changed=${(e: CustomEvent<{ value: string[] }>) =>
              this._set("presence_entities", e.detail.value)}
          ></adlar-picker>
          <div class="grid">${AWAY_FIELDS.map((f) => this._renderNumber(f))}</div>
        </fieldset>

        <fieldset>
          <legend>Pre-heat</legend>
          <div class="toggle">
            <span id="preheat-label">Pre-heat before comfort periods</span>
            ${renderSwitch({
              id: "preheat-enabled",
              checked: s.preheat_enabled,
              disabled: !this.isAdmin || this._saving,
              labelledby: "preheat-label",
              onChange: (checked) => this._set("preheat_enabled", checked),
            })}
          </div>
          <p class="hint">
            Rooms in Auto start heating early, using their learned heat-up rate, so they reach the
            comfort temperature when the comfort period starts.
          </p>
          <div class="grid">${PREHEAT_FIELDS.map((f) => this._renderNumber(f))}</div>
        </fieldset>

        <fieldset>
          <legend>Electricity price</legend>
          <div class="toggle">
            <span id="price-label">Price-aware heating</span>
            ${renderSwitch({
              id: "price-aware",
              checked: s.price_aware,
              disabled: !this.isAdmin || this._saving,
              labelledby: "price-label",
              onChange: (checked) => this._set("price_aware", checked),
            })}
          </div>
          <p class="hint">
            Uses the electricity prices of the heat pump's price settings, at their own resolution
            (half-hour Octopus rates stay half-hourly): cheap periods store heat in the house,
            pre-heat may start in a cheaper period and expensive periods lower eco and away rooms.
            Inactive while no price data is available.
          </p>
          <div class="grid">${PRICE_FIELDS.map((f) => this._renderNumber(f))}</div>
          ${this._renderDispatch()} ${this._renderCharging()}
        </fieldset>

        ${this._renderHotWater()}

        <fieldset>
          <legend>Holiday</legend>
          <div class="grid">${HOLIDAY_FIELDS.map((f) => this._renderNumber(f))}</div>
        </fieldset>

        <fieldset>
          <legend>Manual changes (+/− and thermostat)</legend>
          <p class="hint">How long a target set with +/− or the room thermostat lasts.</p>
          ${OVERRIDE_DURATIONS.map(
            (d) => html`<div class="radio">
              <input
                id=${`od-${d.value}`}
                type="radio"
                name="override_default"
                value=${d.value}
                .checked=${s.override_default === d.value}
                @change=${() => this._set("override_default", d.value)}
              />
              <label for=${`od-${d.value}`}>${d.label}</label>
            </div>`,
          )}
        </fieldset>

        ${this._renderReportDelivery()}
      </fieldset>
      <div class="actions">
        <p role="status" class="muted">${this._message}</p>
        ${this._draft
          ? html`<button class="btn" type="button" @click=${() => (this._draft = null)}>
              Discard changes
            </button>`
          : nothing}
        <button class="btn primary" type="submit" ?disabled=${!this.isAdmin || this._saving}>
          ${this._saving ? "Saving…" : "Save settings"}
        </button>
      </div>
    </form>`;
  }

  static override styles = [
    sharedStyles,
    css`
      :host {
        display: block;
        container-type: inline-size;
      }
      form {
        display: flex;
        flex-direction: column;
        gap: 16px;
        max-inline-size: 960px;
      }
      h2 {
        font-size: 1.25rem;
      }
      fieldset.plain {
        border: none;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 16px;
      }
      .radio {
        display: flex;
        gap: 0.75rem;
        align-items: flex-start;
        padding-block: 6px;
      }
      .radio input {
        margin-block-start: 0.2rem;
      }
      .radio label {
        font-weight: 500;
        cursor: pointer;
      }
      .radio p {
        margin: 0;
      }
      fieldset > p.hint {
        margin: 0 0 4px;
      }
      .toggle {
        display: flex;
        align-items: center;
        gap: 12px;
        min-block-size: 44px;
        font-weight: 500;
      }
      .toggle + p.hint {
        margin-block-end: 12px;
      }
      .field.dispatch {
        margin-block-start: 16px;
      }
      fieldset > adlar-picker {
        margin-block-end: 16px;
      }
      .grid {
        display: grid;
        gap: 16px;
        grid-template-columns: minmax(0, 1fr);
      }
      @container (min-width: 600px) {
        .grid {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }
      }
      .areas {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .areas-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      .areas-top h3 {
        font-size: 1rem;
      }
      .areas p {
        margin: 0;
      }
      .areas p[role="status"]:empty {
        display: none;
      }
      .area-list {
        list-style: none;
        margin: 0;
        padding: 0;
      }
      .area-list li {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 8px 16px;
        padding-block: 8px;
        border-block-start: 1px solid var(--_divider);
      }
      .area-name {
        display: flex;
        flex-direction: column;
      }
      .area-state {
        display: flex;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
      }
      .area-state a {
        color: var(--_accent);
      }
      .actions {
        display: flex;
        justify-content: flex-end;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
      }
      .actions p {
        margin: 0;
        margin-inline-end: auto;
      }
    `,
  ];
}

if (!customElements.get("adlar-hub-settings")) {
  customElements.define("adlar-hub-settings", AdlarHubSettings);
}
