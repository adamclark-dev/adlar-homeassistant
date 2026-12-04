import { LitElement, css, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { mdiArrowLeft, mdiDelete } from "@mdi/js";
import { deleteRoom, errorMessage, saveRoom, suggestArea } from "./api";
import { renderSwitch, watchHaElements, type EntityFilter } from "./controls";
import { sharedStyles } from "./styles";
import type { HomeAssistant, HubConfig, HubStatus, Room } from "./types";
import { areaName, entityName, fireEvent, icon } from "./util";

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
});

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
  };

  private _loadedFor: string | null | undefined = undefined;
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
        this._loadedFor = this.roomId;
      }
      this._message = "";
    }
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

  private async _areaChanged(areaId: string | null): Promise<void> {
    this._patch({ area_id: areaId });
    if (!areaId) return;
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
    this._patch({ trvs, valve_entities });
  }

  private _setValve(trv: string, entity: string | null): void {
    const valve_entities = { ...this._room.valve_entities };
    if (entity) valve_entities[trv] = entity;
    else delete valve_entities[trv];
    this._patch({ valve_entities });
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

  protected override render(): TemplateResult {
    const header = html`<div class="head">
      <button class="icon-btn" type="button" aria-label="Back to overview" @click=${this._back}>
        ${icon(mdiArrowLeft)}
      </button>
      <h2 id="editor-title">${this._isNew ? "Add room" : `Edit ${this._room.name || "room"}`}</h2>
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
              this._patch({ temperature_sensor: e.detail.value })}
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
              this._patch({ window_sensors: e.detail.value })}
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
            changed.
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
      dialog {
        color: var(--_fg);
        background: var(--_card);
        border: none;
        border-radius: var(--_radius);
        padding: 24px;
        max-inline-size: min(28rem, calc(100vw - 32px));
      }
      dialog:modal {
        overscroll-behavior: contain;
      }
      dialog::backdrop {
        background: rgb(0 0 0 / 0.45);
        overflow: hidden;
        overscroll-behavior: contain;
      }
      dialog h1 {
        font-size: 1.25rem;
      }
      dialog .actions {
        justify-content: flex-end;
      }
    `,
  ];
}

if (!customElements.get("adlar-room-editor")) {
  customElements.define("adlar-room-editor", AdlarRoomEditor);
}
