import { LitElement, css, html, nothing, type TemplateResult } from "lit";
import { errorMessage, saveSettings } from "./api";
import { renderSwitch, watchHaElements, type EntityFilter } from "./controls";
import { sharedStyles } from "./styles";
import type {
  FlowControl,
  HomeAssistant,
  HubConfig,
  HubSettings,
  OverrideDuration,
} from "./types";
import { fireEvent } from "./util";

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
  { key: "price_preheat_c", label: "Cheap-hour boost", unit: "°C", min: 0, max: 1, step: 0.1, help: "Added to rooms in comfort or pre-heat during cheap hours (never more than 1 °C above comfort)." },
  { key: "price_setback_c", label: "Expensive-hour setback", unit: "°C", min: 0, max: 5, step: 0.1, help: "Taken off rooms in eco or away during expensive hours (never below 12 °C or the holiday temperature). Comfort periods are never reduced." },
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
  declare isAdmin: boolean;
  declare private _draft: HubSettings | null;
  declare private _saving: boolean;
  declare private _message: string;

  static override properties = {
    hass: { attribute: false },
    entryId: { attribute: false },
    config: { attribute: false },
    isAdmin: { attribute: false },
    _draft: { state: true },
    _saving: { state: true },
    _message: { state: true },
  };

  constructor() {
    super();
    this.isAdmin = false;
    this._draft = null;
    this._saving = false;
    this._message = "";
    watchHaElements(this);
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

        ${GROUPS.map(
          (g) => html`<fieldset>
            <legend>${g.title}</legend>
            <div class="grid">${g.fields.map((f) => this._renderNumber(f))}</div>
          </fieldset>`,
        )}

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
            Uses the electricity prices of the heat pump's price settings: pre-heat may start in a
            cheaper hour, cheap hours add a little warmth and expensive hours lower eco and away
            rooms. Inactive while no price data is available.
          </p>
          <div class="grid">${PRICE_FIELDS.map((f) => this._renderNumber(f))}</div>
        </fieldset>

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
