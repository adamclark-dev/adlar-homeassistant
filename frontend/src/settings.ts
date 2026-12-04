import { LitElement, css, html, nothing, type TemplateResult } from "lit";
import { errorMessage, saveSettings } from "./api";
import { sharedStyles } from "./styles";
import type { FlowControl, HomeAssistant, HubConfig, HubSettings } from "./types";
import { fireEvent } from "./util";

interface NumberField {
  key: Exclude<keyof HubSettings, "flow_control">;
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
