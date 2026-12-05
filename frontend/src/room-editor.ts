import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { mdiArrowLeft, mdiCalendarEdit, mdiDelete } from "@mdi/js";
import { deleteRoom, errorMessage, saveRoom, suggestArea } from "./api";
import { renderSwitch, watchHaElements, type EntityFilter } from "./controls";
import { sharedStyles } from "./styles";
import { dayName, emptyWeek, renderDayBar, renderHourScale, weekIsEmpty } from "./schedule";
import {
  DAYS,
  type AreaSuggestion,
  type HomeAssistant,
  type HubConfig,
  type HubStatus,
  type Room,
  type RoomMode,
} from "./types";
import { areaName, entityName, fireEvent, icon, locale } from "./util";

const MODES: { value: RoomMode; label: string; help: string }[] = [
  { value: "auto", label: "Auto", help: "Follow the week schedule: comfort inside its periods, eco outside." },
  { value: "comfort", label: "Comfort", help: "Always the comfort temperature." },
  { value: "eco", label: "Eco", help: "Always the eco temperature." },
  { value: "off", label: "Off", help: "No heating in this room (valves closed)." },
];

const same = (a: unknown, b: unknown): boolean => JSON.stringify(a) === JSON.stringify(b);

const TRV_FILTER: EntityFilter[] = [{ domain: "climate" }];
const TEMP_FILTER: EntityFilter[] = [{ domain: "sensor", device_class: ["temperature"] }];
const WINDOW_FILTER: EntityFilter[] = [
  { domain: "binary_sensor", device_class: ["window", "door", "opening"] },
];
const VALVE_FILTER: EntityFilter[] = [
  { domain: "number", unit: "%" },
  { domain: "sensor", unit: "%" },
];

const newRoom = (): Room => ({
  name: "",
  area_id: null,
  trvs: [],
  temperature_sensor: null,
  valve_entities: {},
  window_sensors: [],
  comfort_temp: 21,
  eco_temp: 18,
  mode: "comfort",
  weight: 1,
  trv_compensation: true,
  schedule: emptyWeek(),
  use_presence: true,
  follow_area: false,
  auto_created: false,
  area_name: null,
  trv_external_sensor: "auto",
});

type DeviceFields = Pick<Room, "trvs" | "temperature_sensor" | "window_sensors" | "valve_entities">;

export class AdlarRoomEditor extends LitElement {
  declare hass: HomeAssistant;
  declare entryId: string;
  declare config: HubConfig;
  declare status: HubStatus | null;
  /** Room id to edit, or null to create a new room. */
  declare roomId: string | null;
  declare isAdmin: boolean;
  declare basePath: string;
  declare private _room: Room;
  declare private _saving: boolean;
  declare private _message: string;
  declare private _notFound: boolean;
  /** Shown when a device edit stopped the room from following its area. */
  declare private _followNote: string;

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    config: { attribute: false },
    status: { attribute: false },
    roomId: { attribute: false },
    isAdmin: { attribute: false },
    basePath: { attribute: false },
    _room: { state: true },
    _saving: { state: true },
    _message: { state: true },
    _notFound: { state: true },
    _followNote: { state: true },
  };

  private _loadedFor: string | null | undefined = undefined;
  /** The config room the draft was cloned from, to follow outside edits while not dirty. */
  private _base: Room | null = null;
  private _suggestSeq = 0;

  constructor() {
    super();
    this.status = null;
    this.roomId = null;
    this.isAdmin = false;
    this.basePath = "";
    this._room = newRoom();
    this._saving = false;
    this._message = "";
    this._notFound = false;
    this._followNote = "";
    watchHaElements(this);
  }

  protected override willUpdate(changed: PropertyValues<this>): void {
    // (Re)initialise the draft only when switching rooms, not on every config push.
    if ((changed.has("roomId") || changed.has("config")) && this._loadedFor !== this.roomId) {
      if (this.roomId === null) {
        this._room = newRoom();
        this._notFound = false;
        this._loadedFor = null;
      } else if (this.config) {
        const room = this.config.rooms.find((r) => r.id === this.roomId);
        this._notFound = !room;
        if (room) this._room = structuredClone(room);
        this._base = room ?? null;
        this._loadedFor = this.roomId;
      }
      this._message = "";
      this._followNote = "";
    } else if (changed.has("config") && this.roomId !== null && this.config) {
      // Edited elsewhere (an entity, another tab): follow it unless this form has changes.
      const room = this.config.rooms.find((r) => r.id === this.roomId);
      if (!room) {
        this._notFound = true;
      } else if (this._base && !same(room, this._base) && same(this._room, this._base)) {
        this._room = structuredClone(room);
        this._base = room;
      }
    }
  }

  private get _dirty(): boolean {
    return this._base !== null && !same(this._room, this._base);
  }

  private get _isNew(): boolean {
    return this.roomId === null;
  }

  private _patch(patch: Partial<Room>): void {
    this._room = { ...this._room, ...patch };
  }

  /** Climate entities created by this integration (the room thermostats themselves). */
  private _ownClimates(): string[] {
    return Object.values(this.hass.entities ?? {})
      .filter((e) => e.platform === "adlar_heatpump" && e.entity_id.startsWith("climate."))
      .map((e) => e.entity_id);
  }

  /** TRVs of the other rooms (the backend never gives a TRV to two rooms). */
  private _takenTrvs(): Set<string> {
    return new Set(
      (this.config?.rooms ?? []).filter((r) => r.id !== this._room.id).flatMap((r) => r.trvs),
    );
  }

  /** Preview of what the backend applies to a room that follows its area. */
  private _areaDevices(s: AreaSuggestion): DeviceFields {
    const taken = this._takenTrvs();
    const trvs = s.trvs.filter((t) => !taken.has(t));
    const current = this._room.temperature_sensor;
    return {
      trvs,
      temperature_sensor:
        current && s.temperature_sensors.includes(current)
          ? current
          : (s.temperature_sensors[0] ?? null),
      window_sensors: s.window_sensors,
      valve_entities: Object.fromEntries(
        Object.entries(s.valve_entities).filter(([trv]) => trvs.includes(trv)),
      ),
    };
  }

  private async _loadAreaDevices(areaId: string): Promise<void> {
    const seq = ++this._suggestSeq;
    try {
      const s = await suggestArea(this.hass, this.entryId, areaId);
      if (seq !== this._suggestSeq || !this._room.follow_area) return;
      this._patch(this._areaDevices(s));
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    }
  }

  private _setFollow(on: boolean): void {
    this._followNote = "";
    this._patch({ follow_area: on });
    if (on && this._room.area_id) void this._loadAreaDevices(this._room.area_id);
  }

  /** A device field edited by hand: the room stops following its area. */
  private _patchDevices(patch: Partial<DeviceFields>): void {
    const r = this._room;
    const changed = (Object.keys(patch) as (keyof DeviceFields)[]).some(
      (key) => !same(patch[key], r[key]),
    );
    if (!changed) return;
    if (r.follow_area) {
      this._followNote =
        "You changed a device, so this room no longer follows its area. Switch Follow area on again to use the area's devices.";
      this._patch({ ...patch, follow_area: false });
    } else {
      this._patch(patch);
    }
  }

  private async _areaChanged(areaId: string | null): Promise<void> {
    this._patch(areaId ? { area_id: areaId } : { area_id: null, follow_area: false });
    if (!areaId) return;
    if (this._room.follow_area) {
      await this._loadAreaDevices(areaId);
      return;
    }
    const seq = ++this._suggestSeq;
    try {
      const s = await suggestArea(this.hass, this.entryId, areaId);
      if (seq !== this._suggestSeq) return;
      // Fill only what the user has not chosen yet.
      const r = this._room;
      const patch: Partial<Room> = {};
      const filled: string[] = [];
      if (!r.name.trim()) patch.name = areaName(this.hass, areaId);
      if (!r.trvs.length && s.trvs.length) {
        patch.trvs = s.trvs;
        filled.push(`${s.trvs.length} radiator valve${s.trvs.length > 1 ? "s" : ""}`);
      }
      if (!r.temperature_sensor && s.temperature_sensors.length) {
        patch.temperature_sensor = s.temperature_sensors[0] ?? null;
        filled.push("a temperature sensor");
      }
      if (!r.window_sensors.length && s.window_sensors.length) {
        patch.window_sensors = s.window_sensors;
        filled.push(`${s.window_sensors.length} window sensor${s.window_sensors.length > 1 ? "s" : ""}`);
      }
      if (!Object.keys(r.valve_entities).length && Object.keys(s.valve_entities).length) {
        patch.valve_entities = s.valve_entities;
        filled.push("valve position entities");
      }
      this._patch(patch);
      this._message = filled.length
        ? `Filled in ${filled.join(", ")} from ${areaName(this.hass, areaId)}. Check them before saving.`
        : `No new devices found in ${areaName(this.hass, areaId)}.`;
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    }
  }

  private _setTrvs(trvs: string[]): void {
    // Drop valve overrides for TRVs that were removed.
    const valve_entities = Object.fromEntries(
      Object.entries(this._room.valve_entities).filter(([trv]) => trvs.includes(trv)),
    );
    this._patchDevices({ trvs, valve_entities });
  }

  private _setValve(trv: string, entity: string | null): void {
    const valve_entities = { ...this._room.valve_entities };
    if (entity) valve_entities[trv] = entity;
    else delete valve_entities[trv];
    this._patchDevices({ valve_entities });
  }

  private _back(): void {
    fireEvent(this, "hub-navigate", { path: this.basePath || "/" });
  }

  private async _submit(e: SubmitEvent): Promise<void> {
    e.preventDefault();
    const form = e.target as HTMLFormElement;
    const eco = form.querySelector<HTMLInputElement>("#eco");
    eco?.setCustomValidity(
      this._room.eco_temp > this._room.comfort_temp
        ? "Eco temperature should not be higher than the comfort temperature."
        : "",
    );
    if (!form.checkValidity()) {
      form.reportValidity();
      form.querySelector<HTMLElement>(":invalid")?.focus();
      return;
    }
    this._saving = true;
    try {
      const room: Room = { ...this._room, name: this._room.name.trim() };
      if (this._isNew) delete room.id;
      const saved = await saveRoom(this.hass, this.entryId, room);
      fireEvent(this, "room-saved", { room: saved });
      this._back();
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._saving = false;
    }
  }

  private _openDelete(): void {
    this.renderRoot.querySelector<HTMLDialogElement>("#confirm-delete")?.showModal();
  }

  private async _onDialogClose(e: Event): Promise<void> {
    const dialog = e.target as HTMLDialogElement;
    const choice = dialog.returnValue;
    dialog.returnValue = "";
    if (choice !== "delete" || !this.roomId) return;
    this._saving = true;
    try {
      await deleteRoom(this.hass, this.entryId, this.roomId);
      fireEvent(this, "room-deleted", { roomId: this.roomId });
      this._back();
    } catch (err) {
      fireEvent(this, "hub-error", { message: errorMessage(err) });
    } finally {
      this._saving = false;
    }
  }

  private _renderTrvConflicts(): TemplateResult | typeof nothing {
    const rs = this.status?.rooms.find((r) => r.id === this.roomId);
    const conflicts = (rs?.trvs ?? []).filter((t) => t.conflict);
    if (!conflicts.length) return nothing;
    return html`<div class="banner" role="note">
      <ul>
        ${conflicts.map(
          (t) =>
            html`<li>
              ${t.name || entityName(this.hass, t.entity_id)} is also controlled by
              ${t.conflict}. Let only one integration control a radiator valve.
            </li>`,
        )}
      </ul>
    </div>`;
  }

  private _renderExternalStatus(): TemplateResult | typeof nothing {
    const rs = this.status?.rooms.find((r) => r.id === this.roomId);
    const trvs = rs?.trvs ?? [];
    if (!trvs.length) return nothing;
    return html`<ul class="hint external-status">
      ${trvs.map((t) => {
        const ext = t.external_sensor;
        const text = !ext?.supported
          ? "no external sensor input"
          : ext.active
            ? "uses the room sensor"
            : "uses its own sensor";
        return html`<li>${t.name || entityName(this.hass, t.entity_id)}: ${text}</li>`;
      })}
    </ul>`;
  }

  private _renderFollow(): TemplateResult {
    const r = this._room;
    const disabled = !this.isAdmin || this._saving;
    return html`<div class="switch-row">
        <div>
          <span id="follow-label" class="label">Follow area</span>
          <p id="follow-help" class="hint">
            ${r.follow_area
              ? `Devices come from the area ${areaName(this.hass, r.area_id)}. Radiator valves and sensors you add to or remove from the area in Home Assistant are picked up automatically.`
              : "The devices below are picked by hand. Switch on to use the area's devices and keep them in sync."}
          </p>
        </div>
        ${renderSwitch({
          id: "follow-area",
          checked: r.follow_area,
          disabled,
          labelledby: "follow-label",
          onChange: (checked) => this._setFollow(checked),
        })}
      </div>
      ${this._followNote ? html`<p class="banner" role="status">${this._followNote}</p>` : nothing}`;
  }

  private _renderNumber(
    id: string,
    label: string,
    value: number,
    opts: { min: number; max: number; step: number; unit: string; help?: string },
    onInput: (v: number) => void,
  ): TemplateResult {
    return html`<div class="field">
      <label for=${id}>${label} <span class="muted">(${opts.unit})</span></label>
      <input
        id=${id}
        type="number"
        inputmode="decimal"
        required
        min=${opts.min}
        max=${opts.max}
        step=${opts.step}
        .value=${String(value)}
        aria-describedby=${opts.help ? `${id}-help` : nothing}
        @input=${(e: Event) => {
          const input = e.target as HTMLInputElement;
          input.setCustomValidity("");
          if (input.value !== "" && !Number.isNaN(input.valueAsNumber)) onInput(input.valueAsNumber);
        }}
      />
      ${opts.help ? html`<span id=${`${id}-help`} class="hint">${opts.help}</span>` : nothing}
    </div>`;
  }

  private _renderSchedule(): TemplateResult {
    const r = this._room;
    const week = r.schedule ?? emptyWeek();
    const lang = locale(this.hass);
    const href = `${this.basePath}/schedule/${encodeURIComponent(r.id ?? "")}`;
    const summary = weekIsEmpty(week)
      ? "No comfort periods yet: in Auto mode this room stays at its eco temperature."
      : DAYS.map((d) =>
          `${dayName(lang, d, "short")} ${week[d].length ? week[d].map((p) => `${p.start}–${p.end}`).join(", ") : "eco"}`,
        ).join("; ");
    return html`<section class="schedule" aria-labelledby="sched-head">
      <div class="sched-top">
        <h3 id="sched-head">Week schedule</h3>
        ${this._isNew
          ? nothing
          : html`<a
              class="btn"
              href=${href}
              @click=${(e: MouseEvent) => {
                if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                e.preventDefault();
                fireEvent(this, "hub-navigate", { path: href });
              }}
              >${icon(mdiCalendarEdit)} Edit schedule</a
            >`}
      </div>
      ${weekIsEmpty(week)
        ? nothing
        : html`<div class="week" aria-hidden="true">
            ${renderHourScale()}
            ${DAYS.map(
              (d) => html`<div class="week-row">
                <span>${dayName(lang, d, "short")}</span>${renderDayBar(week[d])}
              </div>`,
            )}
          </div>`}
      <p class="hint">${summary}</p>
      ${this._isNew
        ? html`<p class="hint">Save the room first to edit its schedule.</p>`
        : this._dirty
          ? html`<p class="hint">Save this form before editing the schedule, or your changes are lost.</p>`
          : nothing}
    </section>`;
  }

  protected override render(): TemplateResult {
    const header = html`<div class="head">
      <button class="icon-btn" type="button" aria-label="Back to overview" @click=${this._back}>
        ${icon(mdiArrowLeft)}
      </button>
      <h2 id="editor-title">${this._isNew ? "Add room" : `Edit ${this._room.name || "room"}`}</h2>
      ${this._room.follow_area ? html`<span class="badge">From area</span>` : nothing}
    </div>`;

    if (this._notFound) {
      return html`<div class="card">
        ${header}
        <p>This room no longer exists.</p>
      </div>`;
    }

    const r = this._room;
    const disabled = !this.isAdmin || this._saving;
    const tempUnit = this.hass.config.unit_system?.temperature ?? "°C";

    return html`<form class="card" aria-labelledby="editor-title" novalidate @submit=${this._submit}>
        ${header}
        ${this.isAdmin
          ? nothing
          : html`<p class="banner" role="note">Only administrators can change rooms.</p>`}
        ${this._renderTrvConflicts()}

        <fieldset class="plain" ?disabled=${disabled}>
          <div class="grid">
            <div class="field">
              <label for="name">Name <span aria-hidden="true">*</span></label>
              <input
                id="name"
                name="name"
                type="text"
                required
                maxlength="50"
                autocomplete="off"
                .value=${r.name}
                @input=${(e: Event) => this._patch({ name: (e.target as HTMLInputElement).value })}
              />
            </div>
            <adlar-picker
              kind="area"
              label="Area"
              helper="Choosing an area fills in its radiator valves and sensors."
              .hass=${this.hass}
              .value=${r.area_id}
              ?disabled=${disabled}
              @value-changed=${(e: CustomEvent<{ value: string | null }>) =>
                this._areaChanged(e.detail.value)}
            ></adlar-picker>
          </div>
          <p class="muted" role="status">${this._message}</p>
          ${r.area_id ? this._renderFollow() : nothing}

          <adlar-picker
            kind="entity"
            label="Radiator valves (TRVs)"
            helper="Climate entities of the thermostatic radiator valves in this room."
            multiple
            .hass=${this.hass}
            .value=${r.trvs}
            .filters=${TRV_FILTER}
            .exclude=${this._ownClimates()}
            .areaId=${r.area_id}
            ?disabled=${disabled}
            @value-changed=${(e: CustomEvent<{ value: string[] }>) => this._setTrvs(e.detail.value)}
          ></adlar-picker>

          <adlar-picker
            kind="entity"
            label="Room temperature sensor"
            helper="Leave empty to use the average of the valves' own temperatures."
            .hass=${this.hass}
            .value=${r.temperature_sensor}
            .filters=${TEMP_FILTER}
            .areaId=${r.area_id}
            ?disabled=${disabled}
            @value-changed=${(e: CustomEvent<{ value: string | null }>) =>
              this._patchDevices({ temperature_sensor: e.detail.value })}
          ></adlar-picker>

          <adlar-picker
            kind="entity"
            label="Window and door sensors"
            helper="Heating pauses in this room while one of these is open."
            multiple
            .hass=${this.hass}
            .value=${r.window_sensors}
            .filters=${WINDOW_FILTER}
            .areaId=${r.area_id}
            ?disabled=${disabled}
            @value-changed=${(e: CustomEvent<{ value: string[] }>) =>
              this._patchDevices({ window_sensors: e.detail.value })}
          ></adlar-picker>

          ${r.trvs.length
            ? html`<details ?open=${Object.keys(r.valve_entities).length > 0}>
                <summary>Valve position overrides (${Object.keys(r.valve_entities).length})</summary>
                <p class="hint">
                  The valve opening is detected automatically from the TRV (for example Zigbee2MQTT
                  or ZHA "pi_heating_demand" / "position"). Pick an entity only if detection fails.
                </p>
                ${r.trvs.map(
                  (trv) => html`<adlar-picker
                    kind="entity"
                    label=${`Valve % for ${entityName(this.hass, trv)}`}
                    .hass=${this.hass}
                    .value=${r.valve_entities[trv] ?? null}
                    .filters=${VALVE_FILTER}
                    .areaId=${r.area_id}
                    ?disabled=${disabled}
                    @value-changed=${(e: CustomEvent<{ value: string | null }>) =>
                      this._setValve(trv, e.detail.value)}
                  ></adlar-picker>`,
                )}
              </details>`
            : nothing}

          <fieldset>
            <legend>Temperatures</legend>
            <div class="grid three">
              ${this._renderNumber("comfort", "Comfort", r.comfort_temp, { min: 5, max: 30, step: 0.5, unit: tempUnit }, (v) => this._patch({ comfort_temp: v }))}
              ${this._renderNumber("eco", "Eco", r.eco_temp, { min: 5, max: 30, step: 0.5, unit: tempUnit }, (v) => this._patch({ eco_temp: v }))}
              ${this._renderNumber("weight", "Weight", r.weight, { min: 0.1, max: 5, step: 0.1, unit: "×", help: "How much this room counts in the house demand and average." }, (v) => this._patch({ weight: v }))}
            </div>
          </fieldset>

          <fieldset>
            <legend>Mode</legend>
            ${MODES.map(
              (m) => html`<div class="radio">
                <input
                  id=${`mode-${m.value}`}
                  type="radio"
                  name="mode"
                  value=${m.value}
                  .checked=${r.mode === m.value}
                  aria-describedby=${`mode-${m.value}-help`}
                  @change=${() => this._patch({ mode: m.value })}
                />
                <div>
                  <label for=${`mode-${m.value}`}>${m.label}</label>
                  <p id=${`mode-${m.value}-help`} class="hint">${m.help}</p>
                </div>
              </div>`,
            )}
          </fieldset>

          ${this._renderSchedule()}

          <div class="switch-row">
            <div>
              <span id="presence-label" class="label">Follow presence</span>
              <p id="presence-help" class="hint">
                Drop to the away temperature (Settings) when nobody is home. Needs presence
                entities in Settings.
              </p>
            </div>
            ${renderSwitch({
              id: "use-presence",
              checked: r.use_presence,
              disabled,
              labelledby: "presence-label",
              onChange: (checked) => this._patch({ use_presence: checked }),
            })}
          </div>

          <div class="switch-row">
            <div>
              <span id="comp-label" class="label">Sensor compensation</span>
              <p id="comp-help" class="hint">
                Offsets each valve's setpoint by the difference between its own reading and the room
                sensor, so the room (not the radiator) reaches the target.
              </p>
            </div>
            ${renderSwitch({
              id: "compensation",
              checked: r.trv_compensation,
              disabled,
              labelledby: "comp-label",
              onChange: (checked) => this._patch({ trv_compensation: checked }),
            })}
          </div>

          <div class="switch-row">
            <div>
              <span id="external-label" class="label">Use room sensor in the TRVs</span>
              <p id="external-help" class="hint">
                Valves that accept an external temperature (for example Sonoff TRVZB) regulate on
                the room sensor instead of their own reading next to the radiator; compensation is
                then not needed. Falls back to the valve's own sensor when the room sensor is
                unavailable or has not reported for 3 hours.
              </p>
              ${this._renderExternalStatus()}
            </div>
            ${renderSwitch({
              id: "external-sensor",
              checked: (r.trv_external_sensor ?? "auto") === "auto",
              disabled,
              labelledby: "external-label",
              onChange: (checked) => this._patch({ trv_external_sensor: checked ? "auto" : "off" }),
            })}
          </div>
        </fieldset>

        <div class="actions">
          ${!this._isNew && this.isAdmin
            ? html`<button class="btn danger" type="button" ?disabled=${this._saving} @click=${this._openDelete}>
                ${icon(mdiDelete)} Delete room
              </button>`
            : nothing}
          <span class="spacer"></span>
          <button class="btn" type="button" @click=${this._back}>Cancel</button>
          <button class="btn primary" type="submit" ?disabled=${disabled}>
            ${this._saving ? "Saving…" : this._isNew ? "Add room" : "Save room"}
          </button>
        </div>
      </form>

      <dialog id="confirm-delete" aria-labelledby="del-title" aria-describedby="del-desc" @close=${this._onDialogClose}>
        <form method="dialog">
          <h1 id="del-title">Delete ${r.name || "this room"}?</h1>
          <p id="del-desc">
            The room, its entities and its device are removed. The radiator valves themselves are not
            changed.${r.area_id
              ? ` The area ${areaName(this.hass, r.area_id)} is marked "Don't manage", so no room is created for it again. You can manage it again in Settings.`
              : ""}
          </p>
          <div class="actions">
            <button class="btn" value="cancel" autofocus>Cancel</button>
            <button class="btn danger" value="delete">Delete</button>
          </div>
        </form>
      </dialog>`;
  }

  static override styles = [
    sharedStyles,
    css`
      :host {
        display: block;
        container-type: inline-size;
      }
      form.card {
        display: flex;
        flex-direction: column;
        gap: 16px;
        max-inline-size: 960px;
      }
      .head {
        display: flex;
        align-items: center;
        gap: 8px;
        margin-inline-start: -8px;
      }
      .head h2 {
        font-size: 1.25rem;
        overflow-wrap: anywhere;
      }
      fieldset.plain {
        border: none;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 16px;
      }
      fieldset.plain > p[role="status"]:empty {
        display: none;
      }
      fieldset.plain > p {
        margin: 0;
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
        .grid.three {
          grid-template-columns: repeat(3, minmax(0, 1fr));
        }
      }
      details {
        border: 1px solid var(--_divider);
        border-radius: 8px;
        padding: 12px;
      }
      details > * + * {
        margin-block-start: 12px;
      }
      summary {
        cursor: pointer;
        font-weight: 500;
        min-block-size: 32px;
        display: list-item;
      }
      .switch-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 16px;
      }
      .switch-row p {
        margin: 0;
      }
      .actions {
        display: flex;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
      }
      .spacer {
        flex: 1;
      }
      .radio {
        display: flex;
        gap: 0.75rem;
        align-items: flex-start;
        padding-block: 4px;
      }
      .radio input {
        margin-block-start: 0.2rem;
      }
      .radio label {
        font-weight: 500;
        cursor: pointer;
      }
      .radio p,
      .schedule p {
        margin: 0;
      }
      .schedule {
        display: flex;
        flex-direction: column;
        gap: 8px;
        border: 1px solid var(--_divider);
        border-radius: 8px;
        padding: 12px;
      }
      .sched-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      .sched-top h3 {
        font-size: 1rem;
      }
      a.btn {
        text-decoration: none;
      }
      .week {
        display: flex;
        flex-direction: column;
        gap: 4px;
        padding-inline-start: 3rem;
      }
      .week-row {
        position: relative;
      }
      .week-row span {
        position: absolute;
        inset-inline-start: -3rem;
        inset-block-start: -0.3em;
        font-size: 0.75rem;
        color: var(--_fg2);
      }
    `,
  ];
}

if (!customElements.get("adlar-room-editor")) {
  customElements.define("adlar-room-editor", AdlarRoomEditor);
}
