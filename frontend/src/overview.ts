import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { live } from "lit/directives/live.js";
import {
  mdiFire,
  mdiMinus,
  mdiPencil,
  mdiPlus,
  mdiRocketLaunch,
  mdiSnowflakeMelt,
  mdiWindowOpenVariant,
} from "@mdi/js";
import { boostRoom, errorMessage, saveRoom, setEnabled, setRoomMode } from "./api";
import { renderSwitch, watchHaElements } from "./controls";
import { sharedStyles } from "./styles";
import type {
  EffectiveMode,
  HomeAssistant,
  HubConfig,
  HubStatus,
  Room,
  RoomMode,
  RoomStatus,
} from "./types";
import {
  fireEvent,
  fmtCost,
  fmtNum,
  fmtSigned,
  fmtTemp,
  fmtTime,
  icon,
  parseTime,
  reasonText,
  warningText,
} from "./util";

const MODE_LABEL: Record<EffectiveMode, string> = {
  comfort: "Comfort",
  eco: "Eco",
  off: "Off",
  boost: "Boost",
  window: "Window open",
};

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

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    config: { attribute: false },
    status: { attribute: false },
    isAdmin: { attribute: false },
    basePath: { attribute: false },
    _pending: { state: true },
    _busy: { state: true },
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
    </section>`;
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

  private _presetKey(room: Room): "comfort_temp" | "eco_temp" | null {
    return room.mode === "comfort" ? "comfort_temp" : room.mode === "eco" ? "eco_temp" : null;
  }

  private _nudge(room: Room, delta: number): void {
    const key = this._presetKey(room);
    if (!key || !room.id) return;
    const id = room.id;
    const current = this._pending[id] ?? room[key];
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
    const room = this.config.rooms.find((r) => r.id === roomId);
    const key = room && this._presetKey(room);
    if (value === undefined || !room || !key) return;
    this._inflight.add(roomId);
    try {
      const saved = await saveRoom(this.hass, this.entryId, { ...room, [key]: value });
      fireEvent(this, "room-saved", { room: saved });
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
    const eff: EffectiveMode = rs?.effective_mode ?? room.mode;
    const key = this._presetKey(room);
    const pending = this._pending[id];
    const target = pending ?? rs?.target ?? (key ? room[key] : null);
    const boosting = eff === "boost";
    const boostUntil = parseTime(rs?.boost_until);
    const canAdjust = this.isAdmin && key !== null;
    const name = rs?.name ?? room.name;
    const editHref = `${this.basePath}/room/${encodeURIComponent(id)}`;

    return html`<li class="card room" aria-labelledby=${titleId}>
      <div class="room-head">
        <h3 id=${titleId}>${name}</h3>
        <span class="chip mode-${eff}">${MODE_LABEL[eff] ?? eff}</span>
        <span class="flags">
          ${rs?.calling ? html`<span class="calling">${icon(mdiFire, "Calling for heat")}</span>` : nothing}
          ${rs?.window_open ? html`<span class="window">${icon(mdiWindowOpenVariant, "Window open")}</span>` : nothing}
        </span>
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
            @click=${() => this._nudge(room, -TEMP_STEP)}
          >
            ${icon(mdiMinus)}
          </button>
          <output aria-live="polite" class=${pending !== undefined ? "pending" : ""}>
            <span class="visually-hidden">Target</span>
            ${eff === "off" || eff === "window" ? "Off" : fmtTemp(this.hass, target)}
          </output>
          <button
            class="icon-btn"
            type="button"
            aria-label="Raise target"
            ?disabled=${!canAdjust || (target ?? MAX_TEMP) >= MAX_TEMP}
            @click=${() => this._nudge(room, TEMP_STEP)}
          >
            ${icon(mdiPlus)}
          </button>
        </div>
      </div>

      ${this._renderBar(rs?.valve_pct ?? null, `Valve opening in ${name}`)}
      <p class="muted small valve-text">
        Valve ${fmtNum(this.hass, rs?.valve_pct, 0, "%")}
        ${rs?.deficit ? html` · ${fmtNum(this.hass, rs.deficit, 1, "K")} below target` : nothing}
      </p>

      <div class="room-actions">
        <fieldset class="modes" ?disabled=${!this.isAdmin || this._busy[`mode-${id}`]}>
          <legend class="visually-hidden">Mode for ${name}</legend>
          ${(["comfort", "eco", "off"] as RoomMode[]).map(
            (m) => html`<label class="seg">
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
              <span>${MODE_LABEL[m]}</span>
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
        : html`<div class="card empty">
            <p>No rooms yet.</p>
            <p class="muted">
              Add a room, pick its Home Assistant area and the radiator valves (TRVs) in it. The hub
              then controls those valves and steers the heat pump's flow temperature from the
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
      .edit {
        color: var(--_fg2);
        margin-inline-start: auto;
      }
      .flags + .edit {
        margin-inline-start: 0;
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
      .chip.mode-window {
        background: color-mix(in srgb, var(--_accent) 18%, transparent);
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
    `,
  ];
}

if (!customElements.get("adlar-hub-overview")) {
  customElements.define("adlar-hub-overview", AdlarHubOverview);
}
