import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { live } from "lit/directives/live.js";
import {
  mdiAccountMultiple,
  mdiAccountOff,
  mdiAlertCircle,
  mdiChartLine,
  mdiClose,
  mdiFire,
  mdiFlash,
  mdiMinus,
  mdiOpenInNew,
  mdiPencil,
  mdiPlus,
  mdiRocketLaunch,
  mdiSnowflakeMelt,
  mdiTrendingDown,
  mdiTrendingNeutral,
  mdiTrendingUp,
  mdiWaterBoiler,
  mdiWindowOpenVariant,
} from "@mdi/js";
import {
  boostRoom,
  clearOverride,
  errorMessage,
  setEnabled,
  setHoliday,
  setOverride,
  setRoomMode,
} from "./api";
import { renderSwitch, watchHaElements } from "./controls";
import { preheatText } from "./insights";
import { sharedStyles } from "./styles";
import type {
  EffectiveMode,
  HeatOffReason,
  HomeAssistant,
  HubConfig,
  HubStatus,
  PriceLevel,
  Room,
  RoomMode,
  RoomStatus,
  WaterHeaterMode,
  WaterHeaterStatus,
} from "./types";
import {
  fireEvent,
  fmtCost,
  fmtNum,
  fmtSigned,
  fmtTemp,
  fmtTime,
  fmtWhen,
  fromLocalInput,
  icon,
  parseTime,
  reasonText,
  toLocalInput,
  warningText,
} from "./util";

/** House card line while the hub has heating off (the cycle guard shows its own line). */
const HEAT_OFF_TEXT: Partial<Record<HeatOffReason, string>> = {
  rooms_warm: "Heating off: all rooms warm",
  outdoor_warm: "Heating off: warm outside",
  rooms_off: "Heating off: no room is heated",
  satisfied: "Heating off: no room needs heat",
};

const MODE_LABEL: Record<EffectiveMode, string> = {
  comfort: "Comfort",
  eco: "Eco",
  off: "Off",
  boost: "Boost",
  window: "Window open",
  away: "Away",
  holiday: "Holiday",
  override: "Override",
  preheat: "Pre-heat",
};

const WATER_MODE_LABEL: Record<WaterHeaterMode, string> = {
  eco: "Eco",
  auto: "Auto",
  boost: "Boost",
};

const PRICE: Record<PriceLevel, { label: string; icon: string }> = {
  cheap: { label: "Cheap", icon: mdiTrendingDown },
  normal: { label: "Normal", icon: mdiTrendingNeutral },
  expensive: { label: "Expensive", icon: mdiTrendingUp },
};

const ROOM_MODES: { mode: RoomMode; label: string }[] = [
  { mode: "auto", label: "Auto" },
  { mode: "comfort", label: "Comfort" },
  { mode: "eco", label: "Eco" },
  { mode: "off", label: "Off" },
];

const MIN_TEMP = 5;
const MAX_TEMP = 30;
const TEMP_STEP = 0.5;
const SAVE_DELAY_MS = 800;

export class AdlarHubOverview extends LitElement {
  declare hass: HomeAssistant;
  declare entryId: string;
  declare config: HubConfig;
  declare status: HubStatus | null;
  declare isAdmin: boolean;
  declare basePath: string;
  /** room id -> pending preset temperature while +/- presses are debounced. */
  declare private _pending: Record<string, number>;
  declare private _busy: Record<string, boolean>;
  /** Holiday end chosen while holiday mode is off (datetime-local value). */
  declare private _holidayUntil: string;

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    config: { attribute: false },
    status: { attribute: false },
    isAdmin: { attribute: false },
    basePath: { attribute: false },
    _pending: { state: true },
    _busy: { state: true },
    _holidayUntil: { state: true },
  };

  private readonly _timers = new Map<string, ReturnType<typeof setTimeout>>();
  private readonly _inflight = new Set<string>();

  constructor() {
    super();
    this.status = null;
    this.isAdmin = false;
    this.basePath = "";
    this._pending = {};
    this._busy = {};
    this._holidayUntil = "";
    watchHaElements(this);
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    // Flush pending target changes instead of dropping them.
    for (const [roomId, timer] of this._timers) {
      clearTimeout(timer);
      void this._commitTarget(roomId);
    }
    this._timers.clear();
  }

  protected override willUpdate(changed: PropertyValues<this>): void {
    // Keep showing a saved target until the next status push reflects it (no flicker back).
    if (changed.has("status")) {
      const settled = Object.keys(this._pending).filter(
        (id) => !this._timers.has(id) && !this._inflight.has(id),
      );
      if (settled.length) this._dropPending(settled);
    }
  }

  private _dropPending(ids: string[]): void {
    const next = { ...this._pending };
    for (const id of ids) delete next[id];
    this._pending = next;
  }

  private _error(err: unknown): void {
    fireEvent(this, "hub-error", { message: errorMessage(err) });
  }

  private async _run(key: string, fn: () => Promise<unknown>): Promise<void> {
    this._busy = { ...this._busy, [key]: true };
    try {
      await fn();
    } catch (err) {
      this._error(err);
    } finally {
      const { [key]: _, ...rest } = this._busy;
      this._busy = rest;
    }
  }

  // ---- house card ----

  private _heatPumpState(): string {
    const hp = this.status?.heat_pump;
    if (!hp) return "Unknown";
    if (hp.available === false) return "Unavailable";
    if (hp.power === false) return "Off";
    if (hp.defrost) return "Defrosting";
    if (hp.compressor_running) return "Heating";
    if (hp.power) return "Idle";
    return "Unknown";
  }

  private _renderHouse(): TemplateResult {
    const s = this.status;
    const hp = s?.heat_pump ?? null;
    const flow = s?.flow ?? null;
    const demandRoom = this.config.rooms.find((r) => r.id === s?.demand_room_id)?.name;
    const next = parseTime(flow?.next_step_at);
    const hpState = this._heatPumpState();
    const demand = s?.demand_pct ?? null;

    return html`<section class="card house" aria-labelledby="house-title">
      <div class="house-head">
        <div>
          <h2 id="house-title">House</h2>
          <p class="muted hp-state">
            ${hp?.defrost ? icon(mdiSnowflakeMelt) : hp?.compressor_running ? icon(mdiFire) : nothing}
            Heat pump: <strong>${hpState}</strong>${hp?.mode ? html` · ${hp.mode}` : nothing}
          </p>
        </div>
        <div class="master">
          <span id="master-label">Heating hub</span>
          ${renderSwitch({
            id: "master",
            checked: this.config.enabled,
            disabled: !this.isAdmin || this._busy.master,
            labelledby: "master-label",
            onChange: (checked) =>
              this._run("master", async () => {
                const config = await setEnabled(this.hass, this.entryId, checked);
                fireEvent(this, "config-changed", { config });
              }),
          })}
        </div>
      </div>

      <dl class="stats">
        <div><dt>Flow</dt><dd>${fmtTemp(this.hass, hp?.flow_temp)}</dd></div>
        <div><dt>Return</dt><dd>${fmtTemp(this.hass, hp?.return_temp)}</dd></div>
        <div><dt>Outdoor</dt><dd>${fmtTemp(this.hass, hp?.outdoor_temp)}</dd></div>
        <div>
          <dt>Setpoint</dt>
          <dd>
            ${fmtTemp(this.hass, hp?.setpoint)}
            ${flow?.adjustment_c
              ? html`<span class="muted small">(${fmtSigned(this.hass, flow.adjustment_c)})</span>`
              : nothing}
          </dd>
        </div>
        <div><dt>COP</dt><dd>${fmtNum(this.hass, hp?.cop, 2)}</dd></div>
        <div><dt>Power</dt><dd>${fmtNum(this.hass, hp?.power_w, 0, "W")}</dd></div>
        <div><dt>Cost today</dt><dd>${fmtCost(this.hass, hp?.daily_cost)}</dd></div>
        <div>
          <dt>Demand</dt>
          <dd>${fmtNum(this.hass, demand, 0, "%")}${demandRoom ? html` <span class="muted small">· ${demandRoom}</span>` : nothing}</dd>
        </div>
      </dl>
      ${this._renderBar(demand, "House heat demand")}
      <p class="flow muted">
        Flow control: ${reasonText(flow?.reason)}${next
          ? html` · next step ${fmtTime(this.hass, next)}`
          : nothing}
      </p>
      ${this._renderHeatOff()}
      ${this._renderCycling()}
      ${this._renderAway()}
    </section>`;
  }

  /** Why the hub switched heating off (0.12.1); the cycle guard has its own line. */
  private _renderHeatOff(): TemplateResult | typeof nothing {
    const flow = this.status?.flow;
    if (!flow?.heat_off_by_hub || !flow.heat_off_reason) return nothing;
    const text = HEAT_OFF_TEXT[flow.heat_off_reason];
    return text ? html`<p class="flow muted"><strong>${text}</strong></p>` : nothing;
  }

  private _renderCycling(): TemplateResult | typeof nothing {
    const c = this.status?.cycling;
    if (!c) return nothing;
    const until = parseTime(c.guard_until);
    const stats = [
      `${c.starts_24h} compressor start${c.starts_24h === 1 ? "" : "s"} in 24 h`,
      c.median_run_min !== null ? `median run ${fmtNum(this.hass, c.median_run_min, 0, "min")}` : null,
      c.median_off_min !== null ? `off ${fmtNum(this.hass, c.median_off_min, 0, "min")}` : null,
    ].filter((part): part is string => part !== null);
    return html`<p class="flow muted cycling">
      ${c.guard_active
        ? html`<strong>Cycle guard: holding heating off${until
            ? html` until ${fmtTime(this.hass, until)}`
            : nothing}</strong> · `
        : nothing}${stats.join(" · ")}
    </p>`;
  }

  // ---- hot water (Fjord; heated on the hub's schedule when that is on, 0.13.0) ----

  /** "Next heat: 23:30 to 50 °C", "Heating (cheap rate)", ... (null when the schedule is off). */
  private _waterSchedule(w: WaterHeaterStatus): string | null {
    const sch = w.schedule;
    if (!sch || sch.mode === "off" || sch.state === "off") return null;
    const to = sch.target !== null ? ` to ${fmtTemp(this.hass, sch.target)}` : "";
    switch (sch.state) {
      case "cheap_heating":
        return `Heating (cheap rate)${to}`;
      case "legionella":
        return `Legionella heat-up (cheap rate)${to}`;
      case "topup":
        return `Top-up${to}`;
      case "waiting": {
        const next = parseTime(sch.next_start);
        return next ? `Next heat: ${fmtWhen(this.hass, next)}${to}` : "Waiting for a cheap period";
      }
      default:
        return null;
    }
  }

  private _waterState(w: WaterHeaterStatus): string {
    if (!w.available) return "Unavailable";
    if (w.power === false) return "Off";
    if (w.defrost) return "Defrosting";
    if (w.compressor_running && w.heater_running) return "Heating (heat pump and heater)";
    if (w.compressor_running) return "Heating (heat pump)";
    if (w.heater_running) return "Heating (electric heater)";
    if (w.power) return "Idle";
    return "Unknown";
  }

  private _renderWaterHeater(w: WaterHeaterStatus): TemplateResult {
    const titleId = `water-${w.entry_id}`;
    const state = this._waterState(w);
    const deviceHref = w.device_id ? `/config/devices/device/${encodeURIComponent(w.device_id)}` : null;
    const cop = w.cop_last_cycle !== null || w.cop_7d !== null;
    const schedule = this._waterSchedule(w);
    return html`<section class="card water" aria-labelledby=${titleId}>
      <div class="house-head">
        <div>
          <h2 id=${titleId}>${icon(mdiWaterBoiler)} ${w.title}</h2>
          <p class="muted hp-state">
            ${w.defrost
              ? icon(mdiSnowflakeMelt)
              : w.compressor_running
                ? icon(mdiFire)
                : w.heater_running
                  ? icon(mdiFlash)
                  : nothing}
            Hot water: <strong>${state}</strong>
          </p>
          ${schedule
            ? html`<p class="muted hp-state">
                Schedule: <strong>${schedule}</strong>${w.schedule?.user_override
                  ? html` <span class="small">(changed on the unit; until the next period)</span>`
                  : nothing}
              </p>`
            : nothing}
        </div>
        <div class="chips">
          ${w.available && w.power !== null
            ? html`<span class="chip">${w.power ? "On" : "Off"}</span>`
            : nothing}
          ${w.available && w.work_mode
            ? html`<span class="chip">${WATER_MODE_LABEL[w.work_mode] ?? w.work_mode}</span>`
            : nothing}
          ${w.fault_active
            ? html`<span class="chip fault">${icon(mdiAlertCircle)} Compressor protection</span>`
            : nothing}
        </div>
      </div>
      <div class="water-temps">
        <div>
          <span class="visually-hidden">Tank temperature</span>
          <span class="big">${fmtTemp(this.hass, w.water_temp)}</span>
        </div>
        <p class="muted">Setpoint ${fmtTemp(this.hass, w.setpoint)}</p>
      </div>
      <dl class="stats">
        <div><dt>Power</dt><dd>${fmtNum(this.hass, w.power_w, 0, "W")}</dd></div>
        <div><dt>Energy today</dt><dd>${fmtNum(this.hass, w.energy_today_kwh, 2, "kWh")}</dd></div>
        <div><dt>Cost today</dt><dd>${fmtCost(this.hass, w.cost_today)}</dd></div>
        ${cop
          ? html`<div>
              <dt>COP</dt>
              <dd>
                ${fmtNum(this.hass, w.cop_last_cycle, 2)}
                <span class="muted small">last · ${fmtNum(this.hass, w.cop_7d, 2)} 7 d</span>
              </dd>
            </div>`
          : nothing}
      </dl>
      ${w.fault_active && w.fault
        ? html`<p class="muted small">Last fault in the controller's log: ${w.fault}</p>`
        : nothing}
      <p class="water-foot muted small">
        ${w.model} · ${schedule
          ? "heated on the hub's hot water schedule (Settings)."
          : "shown only; the heating hub does not control it."}
        ${deviceHref
          ? html`<a href=${deviceHref}>${icon(mdiOpenInNew)} Open device</a>`
          : nothing}
      </p>
    </section>`;
  }

  private _renderWaterHeaters(): TemplateResult | typeof nothing {
    const heaters = this.status?.water_heaters ?? [];
    if (!heaters.length) return nothing;
    return html`${heaters.map((w) => this._renderWaterHeater(w))}`;
  }

  private _renderPresence(): TemplateResult | typeof nothing {
    const p = this.status?.presence;
    if (!p?.configured) return nothing;
    const since = parseTime(p.away_since);
    return html`<span class="chip presence ${p.home ? "home" : "away"}">
      ${icon(p.home ? mdiAccountMultiple : mdiAccountOff)}
      ${p.home
        ? "Someone home"
        : html`Away${since ? html` since ${fmtWhen(this.hass, since)}` : nothing}`}
    </span>`;
  }

  private _renderPrice(): TemplateResult | typeof nothing {
    const p = this.status?.price;
    if (!p?.enabled) return nothing;
    const lvl = p.level ? PRICE[p.level] : null;
    const until = parseTime(p.until ?? null);
    const untilText = until ? ` until ${fmtWhen(this.hass, until)}` : "";
    const boost = p.boost_c ?? 0;
    let text = `Electricity price: ${lvl ? lvl.label : "unknown"}`;
    if (p.level === "cheap" && p.source === "dispatch") {
      text = `Octopus dispatch: cheap${untilText}`;
    } else if (p.level === "cheap" && boost > 0) {
      text = `Storing heat (cheap rate)${untilText}`;
    } else if (p.level === "expensive" && boost < 0) {
      text = `Saving (expensive rate)${untilText}`;
    } else if (lvl && untilText) {
      text = `Electricity price: ${lvl.label}${untilText}`;
    }
    if (p.dispatch_ignored_reason) {
      // 0.13.0: a dispatch that is not billed at the cheap rate
      text += p.dispatch_ignored_reason === "boost"
        ? " · Octopus dispatch ignored (bump charge)"
        : " · Octopus dispatch ignored (car not charging)";
    }
    return html`<span class="chip price ${p.level ?? "unknown"}">
      ${lvl ? icon(p.source === "dispatch" ? mdiFlash : lvl.icon) : nothing}
      ${text}${boost && Number.isFinite(boost)
        ? html` <span class="muted">(${fmtSigned(this.hass, boost)})</span>`
        : nothing}
    </span>`;
  }

  private _holiday(): { enabled: boolean; until: string | null } {
    const h = this.status?.holiday ?? this.config.holiday;
    const until = parseTime(h?.until ?? null);
    return { enabled: h?.enabled ?? false, until: until ? until.toISOString() : null };
  }

  private _applyHoliday(enabled: boolean, until: string | null): Promise<void> {
    return this._run("holiday", async () => {
      const config = await setHoliday(this.hass, this.entryId, enabled, until);
      fireEvent(this, "config-changed", { config });
    });
  }

  private _holidayUntilChanged(input: HTMLInputElement): void {
    const iso = fromLocalInput(input.value);
    const past = iso !== null && Date.parse(iso) <= Date.now();
    input.setCustomValidity(past ? "Choose a time in the future." : "");
    input.setAttribute("aria-invalid", past ? "true" : "false");
    if (past) {
      input.reportValidity();
      return;
    }
    this._holidayUntil = input.value;
    if (this._holiday().enabled) void this._applyHoliday(true, iso);
  }

  private _renderAway(): TemplateResult {
    const h = this._holiday();
    const untilValue = h.enabled ? toLocalInput(parseTime(h.until)) : this._holidayUntil;
    const disabled = !this.isAdmin || !!this._busy.holiday;
    return html`<div class="away">
      <div class="holiday">
        <div class="master">
          <span id="holiday-label">Holiday mode</span>
          ${renderSwitch({
            id: "holiday",
            checked: h.enabled,
            disabled,
            labelledby: "holiday-label",
            onChange: (checked) =>
              void this._applyHoliday(checked, checked ? fromLocalInput(this._holidayUntil) : null),
          })}
        </div>
        <div class="field until">
          <label for="holiday-until">Until <span class="muted">(optional)</span></label>
          <input
            id="holiday-until"
            type="datetime-local"
            .value=${live(untilValue)}
            min=${toLocalInput(new Date())}
            ?disabled=${disabled}
            aria-invalid="false"
            aria-describedby="holiday-help"
            @change=${(e: Event) => this._holidayUntilChanged(e.target as HTMLInputElement)}
          />
        </div>
        <p id="holiday-help" class="hint">
          ${h.enabled
            ? h.until
              ? `All rooms are at the holiday temperature until ${fmtWhen(this.hass, parseTime(h.until))}.`
              : "All rooms are at the holiday temperature until you switch it off."
            : "Keeps all rooms at the holiday (frost protection) temperature. Leave the end empty to switch it off yourself."}
        </p>
      </div>
      <div class="chips">${this._renderPrice()}${this._renderPresence()}</div>
    </div>`;
  }

  private _renderBar(pct: number | null, label: string): TemplateResult {
    const v = pct === null || !Number.isFinite(pct) ? null : Math.max(0, Math.min(100, pct));
    return html`<div
      class="bar"
      role="meter"
      aria-label=${label}
      aria-valuemin="0"
      aria-valuemax="100"
      aria-valuenow=${ifDefined(v ?? undefined)}
      aria-valuetext=${v === null ? "Unknown" : `${Math.round(v)}%`}
    >
      <div class="bar-fill" style="inline-size: ${v ?? 0}%"></div>
    </div>`;
  }

  // ---- rooms ----

  /** Starting point for +/-: the override target, else the live target, else a preset. */
  private _baseTarget(room: Room, rs: RoomStatus | undefined): number {
    return (
      rs?.override?.target ??
      rs?.target ??
      (room.mode === "eco" || rs?.scheduled_mode === "eco" ? room.eco_temp : room.comfort_temp)
    );
  }

  /** +/- override the target; pointless while off, window open or on holiday. */
  private _canAdjust(room: Room, eff: EffectiveMode): boolean {
    return this.isAdmin && room.mode !== "off" && !["off", "window", "holiday"].includes(eff);
  }

  private _nudge(room: Room, rs: RoomStatus | undefined, delta: number): void {
    if (!room.id) return;
    const id = room.id;
    const current = this._pending[id] ?? this._baseTarget(room, rs);
    const next = Math.min(MAX_TEMP, Math.max(MIN_TEMP, Math.round((current + delta) / TEMP_STEP) * TEMP_STEP));
    this._pending = { ...this._pending, [id]: next };
    clearTimeout(this._timers.get(id));
    this._timers.set(
      id,
      setTimeout(() => {
        this._timers.delete(id);
        void this._commitTarget(id);
      }, SAVE_DELAY_MS),
    );
  }

  private async _commitTarget(roomId: string): Promise<void> {
    const value = this._pending[roomId];
    if (value === undefined) return;
    this._inflight.add(roomId);
    try {
      await setOverride(this.hass, this.entryId, roomId, {
        target: value,
        duration: this.config.settings.override_default,
      });
    } catch (err) {
      this._error(err);
      this._dropPending([roomId]);
    } finally {
      this._inflight.delete(roomId);
    }
  }

  private _renderRoom(room: Room, rs: RoomStatus | undefined): TemplateResult {
    const id = room.id ?? "";
    const titleId = `room-${id}`;
    const eff: EffectiveMode =
      rs?.effective_mode ?? (room.mode === "auto" ? "eco" : room.mode);
    const pending = this._pending[id];
    const target = pending ?? rs?.target ?? null;
    const boosting = eff === "boost";
    const boostUntil = parseTime(rs?.boost_until);
    const canAdjust = this._canAdjust(room, eff);
    const name = rs?.name ?? room.name;
    const editHref = `${this.basePath}/room/${encodeURIComponent(id)}`;
    const insightsHref = `${editHref}/insights`;

    return html`<li class="card room" aria-labelledby=${titleId}>
      <div class="room-head">
        <h3 id=${titleId}>${name}</h3>
        <span class="chip mode-${eff}">${MODE_LABEL[eff] ?? eff}</span>
        ${room.follow_area ? html`<span class="badge">From area</span>` : nothing}
        ${rs?.trvs.some((t) => t.external_sensor?.active)
          ? html`<span class="badge" title="The radiator valves regulate on the room sensor">External sensor</span>`
          : nothing}
        <span class="flags">
          ${rs?.calling ? html`<span class="calling">${icon(mdiFire, "Calling for heat")}</span>` : nothing}
          ${rs?.window_open ? html`<span class="window">${icon(mdiWindowOpenVariant, "Window open")}</span>` : nothing}
        </span>
        <a
          class="icon-btn insights"
          href=${insightsHref}
          aria-label=${`Insights for ${name}`}
          @click=${(e: MouseEvent) => this._navigateClick(e, insightsHref)}
          >${icon(mdiChartLine)}</a
        >
        ${this.isAdmin
          ? html`<a
              class="icon-btn edit"
              href=${editHref}
              aria-label=${`Edit ${name}`}
              @click=${(e: MouseEvent) => this._navigateClick(e, editHref)}
              >${icon(mdiPencil)}</a
            >`
          : nothing}
      </div>

      <div class="temps">
        <div class="current">
          <span class="visually-hidden">Current temperature</span>
          <span class="big">${fmtTemp(this.hass, rs?.temperature)}</span>
        </div>
        <div class="target" role="group" aria-label=${`Target temperature for ${name}`}>
          <button
            class="icon-btn"
            type="button"
            aria-label="Lower target"
            ?disabled=${!canAdjust || (target ?? MIN_TEMP) <= MIN_TEMP}
            @click=${() => this._nudge(room, rs, -TEMP_STEP)}
          >
            ${icon(mdiMinus)}
          </button>
          <output aria-live="polite" class=${pending !== undefined ? "pending" : ""}>
            <span class="visually-hidden">Target</span>
            ${pending === undefined && (eff === "off" || eff === "window")
              ? "Off"
              : fmtTemp(this.hass, target)}
          </output>
          <button
            class="icon-btn"
            type="button"
            aria-label="Raise target"
            ?disabled=${!canAdjust || (target ?? MAX_TEMP) >= MAX_TEMP}
            @click=${() => this._nudge(room, rs, TEMP_STEP)}
          >
            ${icon(mdiPlus)}
          </button>
        </div>
      </div>

      ${this._renderSchedule(room, rs, name)}
      ${this._renderBar(rs?.valve_pct ?? null, `Valve opening in ${name}`)}
      <p class="muted small valve-text">
        Valve ${fmtNum(this.hass, rs?.valve_pct, 0, "%")}
        ${rs?.deficit ? html` · ${fmtNum(this.hass, rs.deficit, 1, "K")} below target` : nothing}
      </p>

      <div class="room-actions">
        <fieldset class="modes" ?disabled=${!this.isAdmin || this._busy[`mode-${id}`]}>
          <legend class="visually-hidden">Mode for ${name}</legend>
          ${ROOM_MODES.map(
            ({ mode: m, label }) => html`<label class="seg">
              <input
                type="radio"
                name=${`mode-${id}`}
                value=${m}
                .checked=${live(room.mode === m)}
                @change=${() =>
                  this._run(`mode-${id}`, async () => {
                    await setRoomMode(this.hass, this.entryId, id, m);
                    fireEvent(this, "room-saved", { room: { ...room, mode: m } });
                  })}
              />
              <span>${label}</span>
            </label>`,
          )}
        </fieldset>
        <button
          class="btn boost"
          type="button"
          aria-pressed=${boosting ? "true" : "false"}
          ?disabled=${!this.isAdmin || this._busy[`boost-${id}`] || room.mode === "off"}
          @click=${() =>
            this._run(`boost-${id}`, () =>
              boostRoom(this.hass, this.entryId, id, boosting ? 0 : undefined),
            )}
        >
          ${icon(mdiRocketLaunch)}
          ${boosting
            ? html`Boost${boostUntil ? html` until ${fmtTime(this.hass, boostUntil)}` : nothing}`
            : "Boost"}
        </button>
      </div>
    </li>`;
  }

  private _renderSchedule(
    room: Room,
    rs: RoomStatus | undefined,
    name: string,
  ): TemplateResult | typeof nothing {
    const id = room.id ?? "";
    const ov = rs?.override ?? null;
    const next = rs?.next_change ?? null;
    const pre = preheatText(this.hass, rs?.preheat);
    const adj = rs?.price_adjust_c ?? 0;
    const price = adj && Number.isFinite(adj) ? adj : 0;
    if (!ov && !next && !pre && !price) return nothing;
    const ovUntil = parseTime(ov?.until);
    const ovWhat =
      ov?.target !== null && ov?.target !== undefined
        ? fmtTemp(this.hass, ov.target)
        : ov?.mode
          ? (MODE_LABEL[ov.mode] ?? ov.mode)
          : "";
    return html`<div class="sched-lines small">
      ${ov
        ? html`<p class="override">
            <span
              >Override${ovWhat ? html` ${ovWhat}` : nothing}
              ${ovUntil ? html`until ${fmtWhen(this.hass, ovUntil)}` : "until cleared"}</span
            >
            ${this.isAdmin
              ? html`<button
                  class="icon-btn clear"
                  type="button"
                  aria-label=${`Clear override in ${name}`}
                  ?disabled=${this._busy[`ov-${id}`]}
                  @click=${() =>
                    this._run(`ov-${id}`, async () => {
                      this._dropPending([id]);
                      await clearOverride(this.hass, this.entryId, id);
                    })}
                >
                  ${icon(mdiClose)}
                </button>`
              : nothing}
          </p>`
        : nothing}
      ${next
        ? html`<p class="muted">
            ${rs?.scheduled_mode ? html`Schedule: ${MODE_LABEL[rs.scheduled_mode]} · ` : nothing}Next:
            ${MODE_LABEL[next.mode] ?? next.mode} at ${fmtWhen(this.hass, parseTime(next.at))}
          </p>`
        : nothing}
      ${pre ? html`<p class="preheat">${pre}</p>` : nothing}
      ${price
        ? html`<p class="muted">
            Price adjustment ${fmtSigned(this.hass, price)}
            (${price > 0 ? "cheap rate" : "expensive rate"})
          </p>`
        : nothing}
    </div>`;
  }

  private _navigateClick(e: MouseEvent, href: string): void {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) {
      return;
    }
    e.preventDefault();
    fireEvent(this, "hub-navigate", { path: href });
  }

  private _renderWarnings(): TemplateResult | typeof nothing {
    const warnings = this.status?.warnings ?? [];
    if (!warnings.length) return nothing;
    const roomName = (rid?: string) => this.config.rooms.find((r) => r.id === rid)?.name;
    return html`<section class="banner" aria-labelledby="warn-title">
      <div>
        <h2 id="warn-title" class="banner-title">
          ${warnings.length === 1 ? "1 warning" : `${warnings.length} warnings`}
        </h2>
        <ul>
          ${warnings.map(
            (w) => html`<li>${warningText(this.hass, w, roomName(w.room_id))}</li>`,
          )}
        </ul>
      </div>
    </section>`;
  }

  protected override render(): TemplateResult {
    const statusById = new Map((this.status?.rooms ?? []).map((r) => [r.id, r]));
    const newHref = `${this.basePath}/room/new`;
    return html`
      ${this._renderWarnings()}
      ${this.config.enabled
        ? nothing
        : html`<p class="banner" role="note">
            The heating hub is off: rooms and the heat pump are not being controlled.
          </p>`}
      ${this._renderHouse()}
      ${this._renderWaterHeaters()}
      <div class="rooms-head">
        <h2 id="rooms-title">Rooms</h2>
        ${this.isAdmin
          ? html`<a
              class="btn primary"
              href=${newHref}
              @click=${(e: MouseEvent) => this._navigateClick(e, newHref)}
              >${icon(mdiPlus)} Add room</a
            >`
          : nothing}
      </div>
      ${this.config.rooms.length
        ? html`<ul class="rooms" aria-labelledby="rooms-title">
            ${this.config.rooms.map((r) => this._renderRoom(r, statusById.get(r.id ?? "")))}
          </ul>`
        : this.config.settings.auto_rooms
          ? html`<div class="card empty">
              <p>No areas with radiator valves found.</p>
              <p class="muted">
                Put your radiator valves (TRVs) in Home Assistant areas and the hub creates a room
                for every area automatically, or add a room manually.
              </p>
            </div>`
          : html`<div class="card empty">
              <p>No rooms yet.</p>
              <p class="muted">
                Add a room, pick its Home Assistant area and the radiator valves (TRVs) in it. The
                hub then controls those valves and steers the heat pump's flow temperature from the
                rooms' real demand.
              </p>
            </div>`}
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
      .small {
        font-size: 0.875rem;
      }
      .banner-title {
        font-size: 1rem;
      }
      .house-head {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: flex-start;
        gap: 12px;
      }
      .house h2 {
        font-size: 1.25rem;
      }
      .hp-state {
        margin: 4px 0 0;
        display: flex;
        align-items: center;
        gap: 4px;
      }
      .hp-state .icon {
        color: var(--_heat);
      }
      .master {
        display: flex;
        align-items: center;
        gap: 12px;
        min-block-size: 44px;
        font-weight: 500;
      }
      .stats {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 12px;
        margin: 16px 0 12px;
      }
      @container (min-width: 520px) {
        .stats {
          grid-template-columns: repeat(4, minmax(0, 1fr));
        }
      }
      .stats div {
        min-inline-size: 0;
      }
      .stats dt {
        color: var(--_fg2);
        font-size: 0.875rem;
      }
      .stats dd {
        margin: 0;
        font-size: 1.125rem;
        font-variant-numeric: tabular-nums;
      }
      .flow {
        margin: 8px 0 0;
        font-size: 0.875rem;
      }
      .bar {
        block-size: 8px;
        border-radius: 4px;
        background: color-mix(in srgb, var(--_fg2) 20%, transparent);
        overflow: hidden;
      }
      .bar-fill {
        block-size: 100%;
        background: var(--_heat);
        border-radius: inherit;
        transition: inline-size 300ms ease;
      }
      .rooms-head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
      }
      .rooms-head h2 {
        font-size: 1.25rem;
      }
      a.btn {
        text-decoration: none;
      }
      .rooms {
        list-style: none;
        margin: 0;
        padding: 0;
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(min(100%, 290px), 1fr));
        gap: 16px;
      }
      .room {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .room-head {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 8px;
        min-block-size: 44px;
      }
      .room-head h3 {
        font-size: 1.125rem;
        overflow-wrap: anywhere;
      }
      .flags {
        display: inline-flex;
        gap: 4px;
        margin-inline-end: auto;
      }
      .calling {
        color: var(--_heat);
      }
      .window {
        color: var(--state-icon-color, var(--_accent));
      }
      .edit,
      .insights {
        color: var(--_fg2);
      }
      .chip {
        font-size: 0.75rem;
        font-weight: 500;
        padding: 2px 8px;
        border-radius: 999px;
        background: color-mix(in srgb, var(--_fg2) 14%, transparent);
        white-space: nowrap;
      }
      .chip.mode-comfort {
        background: color-mix(in srgb, var(--_heat) 18%, transparent);
      }
      .chip.mode-eco {
        background: color-mix(in srgb, var(--_ok) 18%, transparent);
      }
      .chip.mode-boost {
        background: var(--_heat);
        color: #fff;
      }
      .chip.mode-preheat {
        background: color-mix(in srgb, #6250d6 22%, transparent);
      }
      .chip.mode-window,
      .chip.mode-override {
        background: color-mix(in srgb, var(--_accent) 18%, transparent);
      }
      .chip.mode-away,
      .chip.mode-holiday,
      .chip.presence.away {
        background: color-mix(in srgb, var(--_warn) 22%, transparent);
      }
      .chips {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
      }
      .chip.price.cheap {
        background: color-mix(in srgb, var(--_ok) 20%, transparent);
      }
      .chip.price.expensive {
        background: color-mix(in srgb, var(--_warn) 26%, transparent);
      }
      .preheat {
        color: var(--_fg);
        font-weight: 500;
      }
      .chip.presence,
      .chip.price {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        font-size: 0.875rem;
        padding: 4px 10px;
      }
      .away {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-start;
        justify-content: space-between;
        gap: 12px;
        margin-block-start: 12px;
        padding-block-start: 12px;
        border-block-start: 1px solid var(--_divider);
      }
      .holiday {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-end;
        gap: 8px 16px;
        flex: 1 1 20rem;
      }
      .holiday .until {
        inline-size: min(100%, 15rem);
      }
      .holiday .hint {
        margin: 0;
        flex-basis: 100%;
      }
      .sched-lines p {
        margin: 0;
      }
      .override {
        display: flex;
        align-items: center;
        gap: 4px;
        color: var(--_accent);
        font-weight: 500;
      }
      .override .clear {
        inline-size: 32px;
        block-size: 32px;
        color: var(--_fg2);
      }
      .override .clear .icon {
        inline-size: 18px;
        block-size: 18px;
      }
      .temps {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      .big {
        font-size: 2rem;
        font-weight: 400;
        font-variant-numeric: tabular-nums;
      }
      .target {
        display: flex;
        align-items: center;
        gap: 2px;
      }
      .target output {
        min-inline-size: 5.5ch;
        text-align: center;
        font-variant-numeric: tabular-nums;
        font-weight: 500;
      }
      .target output.pending {
        color: var(--_accent);
      }
      .valve-text {
        margin: 0;
      }
      .room-actions {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
        margin-block-start: auto;
      }
      .modes {
        display: inline-flex;
        border: 1px solid var(--_divider);
        border-radius: 20px;
        padding: 0;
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
        padding: 0.45em 0.9em;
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
      .modes:disabled .seg input {
        cursor: not-allowed;
      }
      .modes:disabled {
        opacity: 0.6;
      }
      .boost[aria-pressed="true"] {
        background: var(--_heat);
        border-color: var(--_heat);
        color: #fff;
      }
      .empty p {
        margin: 0 0 8px;
      }
      .water h2 {
        font-size: 1.25rem;
        display: flex;
        align-items: center;
        gap: 8px;
        overflow-wrap: anywhere;
      }
      .water h2 .icon {
        color: var(--_accent);
      }
      .water-temps {
        display: flex;
        align-items: baseline;
        flex-wrap: wrap;
        gap: 4px 16px;
        margin-block-start: 12px;
      }
      .water-temps p {
        margin: 0;
      }
      .water .stats {
        margin-block-end: 8px;
      }
      .water p.small {
        margin: 4px 0 0;
      }
      .water-foot {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 4px 12px;
      }
      .water-foot a {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        min-block-size: 44px;
        color: var(--_accent);
      }
      .chip.fault {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        background: color-mix(in srgb, var(--_warn) 26%, transparent);
      }
    `,
  ];
}

if (!customElements.get("adlar-hub-overview")) {
  customElements.define("adlar-hub-overview", AdlarHubOverview);
}
